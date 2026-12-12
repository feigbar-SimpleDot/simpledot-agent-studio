"""issue #270 守护: 孤儿对账三处减法 —— 时间门 (每 5min 至多对账一次) /
扫描 SQL 排除终态 / 每卡去重告警 (首见 WARNING, 再见 DEBUG)。
"""
import inspect
import logging
import sqlite3

import pytest

from mw.ledger import Ledger
from mw import reaper as reaper_mod


@pytest.fixture(autouse=True)
def _reset_orphan_state():
    """#270 模块级状态在测试间隔离 (进程内 set/last_ts 会跨用例残留)。"""
    reaper_mod._ORPHAN_ALERTED.clear()
    reaper_mod._orphan_reconcile_last_ts = 0.0
    yield
    reaper_mod._ORPHAN_ALERTED.clear()
    reaper_mod._orphan_reconcile_last_ts = 0.0


def _make_kanban(path, rows):
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, title TEXT, "
              "status TEXT)")
    c.executemany("INSERT INTO tasks VALUES (?,?,?)", rows)
    c.commit()
    c.close()


# ── 扫描 SQL 排除终态 ───────────────────────────────────────────────

def test_scan_sql_excludes_terminal_statuses():
    src = inspect.getsource(reaper_mod._reconcile_orphan_cards)
    assert "NOT IN ('archived', 'completed', 'failed')" in src


def test_terminal_status_cards_not_scanned(tmp_path, monkeypatch, caplog):
    kb = str(tmp_path / "kanban.db")
    _make_kanban(kb, [
        ("t_done", "完成卡", "completed"),
        ("t_fail", "失败卡", "failed"),
        ("t_arch", "归档卡", "archived"),
        ("t_live", "活孤儿", "ready"),
    ])
    monkeypatch.setenv("MW_KANBAN_DB", kb)
    led = Ledger(str(tmp_path / "ledger.db"))
    try:
        results = []
        with caplog.at_level(logging.WARNING, logger="mw.reaper"):
            n = reaper_mod._reconcile_orphan_cards(led, results)
    finally:
        led.close()
    assert n == 1  # 只有 t_live 进扫描
    msgs = [r.getMessage() for r in caplog.records
            if "orphan-reconcile" in r.getMessage()]
    assert any("t_live" in m for m in msgs)
    assert not any("t_done" in m or "t_fail" in m or "t_arch" in m
                   for m in msgs)


# ── 告警去重 ────────────────────────────────────────────────────────

def test_orphan_alert_deduped_after_first_warning(tmp_path, monkeypatch,
                                                  caplog):
    kb = str(tmp_path / "kanban.db")
    _make_kanban(kb, [("t_dup", "孤儿卡", "ready")])
    monkeypatch.setenv("MW_KANBAN_DB", kb)
    led = Ledger(str(tmp_path / "ledger.db"))
    try:
        with caplog.at_level(logging.DEBUG, logger="mw.reaper"):
            n1 = reaper_mod._reconcile_orphan_cards(led, [])
            warn1 = [r for r in caplog.records
                     if "orphan-reconcile" in r.getMessage()
                     and r.levelno == logging.WARNING]
            caplog.clear()
            n2 = reaper_mod._reconcile_orphan_cards(led, [])
            recs2 = [r for r in caplog.records
                     if "orphan-reconcile" in r.getMessage()]
    finally:
        led.close()
    assert n1 == 1 and n2 == 1  # 计数照常
    assert len(warn1) == 1  # 首见 WARNING
    assert not [r for r in recs2 if r.levelno == logging.WARNING]  # 再见无
    assert [r for r in recs2 if r.levelno == logging.DEBUG]  # 降级 DEBUG


# ── 时间门 ──────────────────────────────────────────────────────────

def test_orphan_reconcile_time_gate_5min():
    t0 = 1_700_000_000.0
    assert reaper_mod._orphan_reconcile_due(now=t0) is True
    assert reaper_mod._orphan_reconcile_due(now=t0 + 15) is False
    assert reaper_mod._orphan_reconcile_due(now=t0 + 299.9) is False
    assert reaper_mod._orphan_reconcile_due(now=t0 + 300) is True


def test_orphan_reconcile_time_gate_monkeypatch_time(monkeypatch):
    fake = {"t": 1000.0}
    monkeypatch.setattr(reaper_mod.time, "time", lambda: fake["t"])
    assert reaper_mod._orphan_reconcile_due() is True
    assert reaper_mod._orphan_reconcile_due() is False
    fake["t"] += 301
    assert reaper_mod._orphan_reconcile_due() is True


def test_reap_once_gates_orphan_reconcile():
    src = inspect.getsource(reaper_mod.reap_once)
    assert "_orphan_reconcile_due()" in src
    assert "_reconcile_orphan_cards" in src
