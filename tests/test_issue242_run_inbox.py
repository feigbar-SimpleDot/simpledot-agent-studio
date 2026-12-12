"""issue #242 守护: run 级 inbox 真相源 (RULING R-1)。

覆盖 (任务书守护清单):
  G1 迁移幂等 (v3→v4 重跑无害)
  G2 launch 补建行 (ensure_run_row: created / backfilled / exists)
  G3 dispatch 三字段写入 (mark_card_takeover)
  G4 结算清 current_card_id (clear_current_card, takeover_at 保留)
  G5 孤儿卡对账告警 (_reconcile_orphan_cards → log.warning)
  G6 影子判据日志存在 (_shadow_takeover_verdict + _shadow_log_diff)
  G7 收口点接线 (launch/dispatch/结算/reap_once 源码级接线断言)
"""
import inspect
import json
import logging
import sqlite3
import time

import pytest

from mw.schedule import ScheduleStore, SCHEMA_VERSION, _SCHEDULE_TASKS_DDL
from mw.ledger import Ledger
from mw import reaper as reaper_mod
from mw import harvest as harvest_mod
from mw import pipeline as pipeline_mod
from mw import console as console_mod

NEW_COLS = {"current_worker", "takeover_at", "current_card_id"}


def _cols(db_path):
    c = sqlite3.connect(db_path)
    try:
        return {r[1] for r in c.execute("PRAGMA table_info(schedule_tasks)")}
    finally:
        c.close()


# ── G1: v4 迁移 ─────────────────────────────────────────────────────

def test_v4_fresh_db_has_three_columns(tmp_path):
    db = str(tmp_path / "schedule.db")
    ScheduleStore(db).ensure_schema()
    assert NEW_COLS <= _cols(db)
    c = sqlite3.connect(db)
    try:
        v = c.execute("SELECT value FROM schedule_settings "
                      "WHERE key='schema_version'").fetchone()[0]
    finally:
        c.close()
    assert int(v) == SCHEMA_VERSION == 4


def _make_v3_db(db):
    """手工造一个 v3 存量库 (无 v4 三列, 版本行=3, 含数据行)。"""
    c = sqlite3.connect(db)
    c.execute("""
CREATE TABLE schedule_tasks (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, detail TEXT NOT NULL,
    priority TEXT NOT NULL DEFAULT 'normal'
        CHECK(priority IN ('urgent','high','normal','low')),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending','paused','running','done','cancelled','hold')),
    added_at REAL NOT NULL, executed_at REAL, finished_at REAL,
    added_by TEXT NOT NULL DEFAULT '', workflow TEXT NOT NULL DEFAULT 'auto',
    workspace TEXT NOT NULL DEFAULT '', session_id TEXT, run_id TEXT,
    last_error TEXT, updated_at REAL NOT NULL)""")
    c.execute("CREATE TABLE schedule_settings (key TEXT PRIMARY KEY, "
              "value TEXT NOT NULL)")
    c.execute("INSERT INTO schedule_settings VALUES "
              "('auto_execute_enabled','1'),('schema_version','3')")
    c.execute("INSERT INTO schedule_tasks(id,title,detail,added_at,status,"
              "updated_at) VALUES('t1','旧任务','d',1.0,'pending',1.0)")
    c.commit()
    c.close()


def test_v4_migration_idempotent_rerun_harmless(tmp_path):
    db = str(tmp_path / "schedule.db")
    _make_v3_db(db)
    assert not (NEW_COLS & _cols(db))
    store = ScheduleStore(db)
    store.ensure_schema()
    assert NEW_COLS <= _cols(db)
    # 重跑无害 (幂等): 再迁移两次不报错、列不丢、数据不丢
    store.ensure_schema()
    store.ensure_schema()
    assert NEW_COLS <= _cols(db)
    row = store.get("t1")
    assert row is not None and row["title"] == "旧任务"
    assert row["current_worker"] is None and row["takeover_at"] is None
    assert row["current_card_id"] is None
    # 新库 DDL 与迁移后 schema 单一真相源: 三列都在建表 DDL 常量里
    for col in NEW_COLS:
        assert col in _SCHEDULE_TASKS_DDL


# ── G2: launch 补建行 ───────────────────────────────────────────────

def test_ensure_run_row_creates_when_absent(tmp_path):
    store = ScheduleStore(str(tmp_path / "schedule.db"))
    r = store.ensure_run_row("run_a", "sess_direct", "做一件大事")
    assert r == "created"
    row = store.get_by_run_id("run_a")
    assert row is not None
    assert row["status"] == "running"
    assert row["run_id"] == "run_a"
    assert row["session_id"] == "sess_direct"
    assert row["title"] == "做一件大事"
    # 幂等: 同 run 再 launch ⇒ exists, 不重复建行
    assert store.ensure_run_row("run_a", "sess_direct", "做一件大事") == "exists"
    assert len([x for x in store.list_all() if x["run_id"] == "run_a"]) == 1


def test_ensure_run_row_backfills_existing_queue_row(tmp_path):
    store = ScheduleStore(str(tmp_path / "schedule.db"))
    q = store.create("队列发起的任务")  # 队列行 (pending, 无 run_id)
    # 模拟 _observe_running 之前的状态: session_id 已挂, run_id 未回填
    c = sqlite3.connect(store.path)
    c.execute("UPDATE schedule_tasks SET session_id='sess_q' WHERE id=?",
              (q["id"],))
    c.commit()
    c.close()
    r = store.ensure_run_row("run_q", "sess_q", "队列发起的任务")
    assert r == "backfilled"
    row = store.get(q["id"])
    assert row["run_id"] == "run_q"
    assert row["status"] == "pending"  # 已有行只回填 run_id, 不动状态机
    # 没有多建一行
    assert len([x for x in store.list_all() if x["run_id"] == "run_q"]) == 1


# ── G3: dispatch 三字段写入 ─────────────────────────────────────────

def test_mark_card_takeover_writes_three_fields(tmp_path):
    store = ScheduleStore(str(tmp_path / "schedule.db"))
    store.ensure_run_row("run_t", "s", "t")
    now = time.time()
    assert store.mark_card_takeover("run_t", "coder", now, "card_1") is True
    row = store.get_by_run_id("run_t")
    assert row["current_worker"] == "coder"
    assert row["takeover_at"] == pytest.approx(now)
    assert row["current_card_id"] == "card_1"
    # 下一张卡接手 ⇒ 三字段整体覆盖
    now2 = now + 60
    assert store.mark_card_takeover("run_t", "tester", now2, "card_2")
    row = store.get_by_run_id("run_t")
    assert (row["current_worker"], row["current_card_id"]) == ("tester", "card_2")
    assert row["takeover_at"] == pytest.approx(now2)
    # 无此 run ⇒ False (调用方 best-effort, 对账兜底)
    assert store.mark_card_takeover("nope", "x", now, "y") is False


# ── G4: 结算清 current_card_id ──────────────────────────────────────

def test_clear_current_card_keeps_takeover_at(tmp_path):
    store = ScheduleStore(str(tmp_path / "schedule.db"))
    store.ensure_run_row("run_c", "s", "t")
    now = time.time()
    store.mark_card_takeover("run_c", "coder", now, "card_9")
    assert store.clear_current_card("run_c") is True
    row = store.get_by_run_id("run_c")
    assert row["current_card_id"] is None
    # takeover_at 保留至下次 dispatch 覆盖 (R-1.4 口径)
    assert row["takeover_at"] == pytest.approx(now)
    assert row["current_worker"] == "coder"
    assert store.clear_current_card("nope") is False


# ── G5: 孤儿卡对账告警 ──────────────────────────────────────────────

def _make_fake_kanban(path):
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, title TEXT, "
              "status TEXT)")
    c.execute("INSERT INTO tasks VALUES ('card_owned','链内卡','in_progress')")
    c.execute("INSERT INTO tasks VALUES ('card_orphan','问答卡','todo')")
    c.execute("INSERT INTO tasks VALUES ('card_arch','归档卡','archived')")
    c.commit()
    c.close()


def test_orphan_reconcile_warns_only_orphans(tmp_path, monkeypatch, caplog):
    kb = str(tmp_path / "kanban.db")
    _make_fake_kanban(kb)
    monkeypatch.setenv("MW_KANBAN_DB", kb)
    # issue #270: 告警去重为模块级状态 —— 清锚保证首见 WARNING (被测语义不变)
    reaper_mod._ORPHAN_ALERTED.clear()
    led = Ledger(str(tmp_path / "ledger.db"))
    try:
        led.put_contract("card_owned", {"required_files": []})
        led.conn.execute("UPDATE harvest_contracts SET team_work_run_id='r1' "
                         "WHERE task_id='card_owned'")
        led.conn.commit()
        results = []
        with caplog.at_level(logging.WARNING, logger="mw.reaper"):
            n = reaper_mod._reconcile_orphan_cards(led, results)
    finally:
        led.close()
    assert n == 1
    msgs = [r.getMessage() for r in caplog.records
            if "orphan-reconcile" in r.getMessage()]
    assert any("card_orphan" in m for m in msgs)
    assert not any("card_owned" in m for m in msgs)
    assert not any("card_arch" in m for m in msgs)
    assert any(x.get("trigger") == "orphan_reconcile" for x in results)


def test_orphan_reconcile_missing_kanban_is_noop(tmp_path, monkeypatch):
    monkeypatch.setenv("MW_KANBAN_DB", str(tmp_path / "absent.db"))
    led = Ledger(str(tmp_path / "ledger.db"))
    try:
        assert reaper_mod._reconcile_orphan_cards(led, []) == 0
    finally:
        led.close()


# ── G6: 影子判据 + 日志存在 ─────────────────────────────────────────

def _shadow_setup(tmp_path, monkeypatch, takeover_at, last_resp):
    monkeypatch.setenv("MW_SCHEDULE_DB", str(tmp_path / "schedule.db"))
    store = ScheduleStore(str(tmp_path / "schedule.db"))
    store.ensure_run_row("run_s", "s", "t")
    store.mark_card_takeover("run_s", "coder", takeover_at, "card_s")
    led = Ledger(str(tmp_path / "ledger.db"))
    led.put_contract("card_s", {"required_files": []})
    led.conn.execute("UPDATE harvest_contracts SET team_work_run_id='run_s' "
                     "WHERE task_id='card_s'")
    led.conn.commit()
    monkeypatch.setattr(harvest_mod, "session_last_msg_ts",
                        lambda reg, sid, **kw: last_resp)
    return led, store


def test_shadow_verdict_reap_when_both_stale(tmp_path, monkeypatch):
    now = time.time()
    led, _ = _shadow_setup(tmp_path, monkeypatch,
                           takeover_at=now - 4000, last_resp=now - 600)
    try:
        v = reaper_mod._shadow_takeover_verdict(
            led, "card_s", {"profile": "coder", "session_id": "sid"},
            {"coder": {"api_url": "http://x"}}, now, 1800, 120)
        assert v["verdict"] == "reap"
        assert "takeover_age=" in v["detail"]
    finally:
        led.close()


def test_shadow_verdict_keep_when_worker_fresh(tmp_path, monkeypatch):
    now = time.time()
    led, _ = _shadow_setup(tmp_path, monkeypatch,
                           takeover_at=now - 4000, last_resp=now - 5)
    try:
        v = reaper_mod._shadow_takeover_verdict(
            led, "card_s", {"profile": "coder", "session_id": "sid"},
            {"coder": {"api_url": "http://x"}}, now, 1800, 120)
        assert v["verdict"] == "keep"
    finally:
        led.close()


def test_shadow_verdict_skip_when_last_response_unknown(tmp_path, monkeypatch):
    now = time.time()
    led, _ = _shadow_setup(tmp_path, monkeypatch,
                           takeover_at=now - 4000, last_resp=None)
    try:
        v = reaper_mod._shadow_takeover_verdict(
            led, "card_s", {"profile": "coder", "session_id": "sid"},
            {"coder": {"api_url": "http://x"}}, now, 1800, 120)
        assert v["verdict"] == "skip"  # fail-closed: 读不到 ≠ 死
        assert v["detail"] == "last_response_unknown"
    finally:
        led.close()


def test_shadow_log_diff_emits_log_line(caplog):
    with caplog.at_level(logging.INFO, logger="mw.reaper"):
        reaper_mod._shadow_log_diff(
            "card_x", {"verdict": "reap", "detail": "d1"}, "reap")
        reaper_mod._shadow_log_diff(
            "card_y", {"verdict": "keep", "detail": "d2"}, "reap")
        reaper_mod._shadow_log_diff(
            "card_z", {"verdict": "skip", "detail": "no_run"}, "keep")
    msgs = [r.getMessage() for r in caplog.records
            if "shadow-criterion" in r.getMessage()]
    assert len(msgs) == 3
    assert "old=reap shadow=reap diff=AGREE" in msgs[0]
    assert "old=reap shadow=keep diff=DIFF" in msgs[1]
    assert "diff=UNKNOWN" in msgs[2]


# ── G7: 收口点接线 (源码级真断言) ───────────────────────────────────

def test_launch_wires_ensure_run_row():
    src = inspect.getsource(console_mod.api_team_work_launch)
    assert "ensure_run_row" in src


def test_dispatch_wires_mark_card_takeover():
    src = inspect.getsource(pipeline_mod.dispatch)
    assert "mark_card_takeover" in src
    # takeover_at 与 marker.started_at 同刻 (同一个 _started_at)
    assert "started_at=_started_at" in src
    assert "_started_at, task_id)" in src


def test_harvest_teardown_wires_clear_current_card():
    src = inspect.getsource(harvest_mod._harvest_inner)
    assert "clear_current_card" in src


def test_reap_once_wires_orphan_reconcile():
    src = inspect.getsource(reaper_mod.reap_once)
    assert "_reconcile_orphan_cards" in src


def test_reap_one_task_wires_shadow_without_changing_old_criteria():
    src = inspect.getsource(reaper_mod._reap_one_task)
    assert "_shadow_takeover_verdict" in src
    assert "_shadow_log_diff" in src
    # 旧四件套判据仍在 (影子模式只加不改): started_at 锚 + 活体 + hard_cap
    assert "_worker_alive_for_reap" in src
    assert "hard_cap" in src
    assert "eff_started" in src
