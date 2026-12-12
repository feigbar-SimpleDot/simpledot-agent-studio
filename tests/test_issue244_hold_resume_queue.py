"""tests/test_issue244_hold_resume_queue.py — #244 挂起恢复排队化守护测试。

依据: docs/issue-L/TRIAGE.md #244 小节 + 任务卡 s3-impl-244。

语义 (issue #244 用户改判):
  - resume 遇「已有 ACTIVE run」不再 409 拒绝 ⇒ 受理并登记「resume 排队」
    意图 (hold_reason 前缀编码 'resume_queued|<epoch>|<actor>|<原 reason>',
    零 schema 变更);
  - 当前 ACTIVE run 结束 (close 收口点主触发 + reaper 轮询兜底双保险) 后
    自动恢复, 复用 resume_held_for_run 队顶语义 (hold→pending 且 added_at
    置 min(pending)-1);
  - 排队按登记时刻先到先恢复; 恢复生效时剥前缀还原原 hold_reason。

覆盖:
  LG  ledger 层: mark/already/非 HOLD None / resume 剥前缀 / pop 快速路径
      与先到先恢复排序
  EP  端点层: 占用时排队受理 (queued / 幂等 was_already) + resume_queued 事件
  DR  close 收口点 drain: 关 ACTIVE ⇒ 排队 run 自动 ACTIVE + 队顶联动
  RP  reaper 兜底: 无 ACTIVE 时兑现排队 / 有 ACTIVE no-op
  CL  排队中的 HOLD run 仍可 close (退出队列)

跑法: pytest tests/test_issue244_hold_resume_queue.py -v
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import mw.console as console  # noqa: E402
import mw.ledger as ledger_mod  # noqa: E402
from mw.ledger import Ledger  # noqa: E402
from mw import reaper as R  # noqa: E402
from mw import schedule as S  # noqa: E402


@pytest.fixture()
def env(tmp_path, monkeypatch):
    """临时 ledger.db 注入 console.LEDGER_DB + MW_SCHEDULE_DB (照 #210 套件)。"""
    led_path = str(tmp_path / "ledger.db")
    monkeypatch.setattr(console, "LEDGER_DB", led_path)
    monkeypatch.setenv("MW_SCHEDULE_DB", str(tmp_path / "schedule.db"))
    monkeypatch.setenv("MW_LEDGER_DB", led_path)
    led = Ledger(led_path)
    yield led, led_path
    led.close()


class _FakeClock:
    """可控时钟: 让排队登记时刻严格递增, 排序断言确定化。"""

    def __init__(self):
        self.t = 1_000_000.0

    def time(self):
        self.t += 1.0
        return self.t


@pytest.fixture()
def clock(monkeypatch):
    fake = _FakeClock()
    monkeypatch.setattr(ledger_mod, "time", fake)
    return fake


def _events(led):
    return [r["event_type"] for r in led.conn.execute(
        "SELECT event_type FROM mw_events").fetchall()]


# ════════════════════════════════════════════════════════════════════
# LG: ledger 层排队意图原语
# ════════════════════════════════════════════════════════════════════
def test_lg_mark_and_resume_strips_marker(env):
    led, _ = env
    led.create_team_work_run("r1", "s1", "需求")
    led.hold_team_work("r1", reason="卡死", actor="main")
    assert led.mark_resume_queued("r1", actor="op") == "queued"
    r = led.get_team_work("r1")
    assert r["status"] == "HOLD"  # 排队不改 run 态
    assert str(r["hold_reason"]).startswith("resume_queued|")
    assert str(r["hold_reason"]).endswith("|卡死")  # 原 hold_reason 保留
    # 幂等: 重复登记 ⇒ already, 不叠加前缀
    assert led.mark_resume_queued("r1", actor="op") == "already"
    assert led.get_team_work("r1")["hold_reason"].count("resume_queued|") == 1
    # 恢复生效 ⇒ 剥前缀还原原 hold_reason
    assert led.resume_team_work("r1", actor="user") == "ACTIVE"
    assert led.get_team_work("r1")["hold_reason"] == "卡死"


def test_lg_mark_requires_hold(env):
    led, _ = env
    led.create_team_work_run("r1", "s1", "需求")
    assert led.mark_resume_queued("r1", actor="op") is None      # ACTIVE
    assert led.mark_resume_queued("nope", actor="op") is None    # 不存在
    led.close_team_work("r1", "t", final_status="CLOSED")
    assert led.mark_resume_queued("r1", actor="op") is None      # 终态


def test_lg_pop_due_ordering_and_active_guard(env, clock):
    led, _ = env
    led.create_team_work_run("r1", "s1", "需求1")
    led.hold_team_work("r1", reason="h1", actor="m")
    led.mark_resume_queued("r1", actor="op")
    led.create_team_work_run("r2", "s2", "需求2")
    led.hold_team_work("r2", reason="h2", actor="m")
    led.mark_resume_queued("r2", actor="op")
    # 无 ACTIVE ⇒ 排队先到者 (r1) 先兑现
    assert led.pop_due_resume_queued_run() == "r1"
    q = led.list_resume_queued_runs()
    assert [d["run_id"] for d in q] == ["r1", "r2"]
    assert q[0]["resume_queued_at"] < q[1]["resume_queued_at"]
    # 有 ACTIVE ⇒ 快速路径拒绝兑现
    led.resume_team_work("r1", actor="u")  # r1 变 ACTIVE
    assert led.pop_due_resume_queued_run() is None


# ════════════════════════════════════════════════════════════════════
# EP: resume 端点排队受理
# ════════════════════════════════════════════════════════════════════
def test_ep_resume_occupied_queues_instead_of_409(env):
    led, _ = env
    led.create_team_work_run("r1", "s1", "需求1")
    console.api_team_work_hold("r1", {"actor": "main"})
    led.create_team_work_run("r2", "s2", "需求2")  # 占用 ACTIVE 位
    resp = console.api_team_work_hold_resume("r1", {"actor": "user"})
    assert resp["ok"] is True and resp.get("queued") is True
    assert resp["status"] == "HOLD" and resp.get("was_already") is False
    assert "排队" in resp["note"]
    assert led.get_team_work("r1")["status"] == "HOLD"
    assert "team_work.resume_queued" in _events(led)
    # 再点 ⇒ 幂等 was_already
    resp2 = console.api_team_work_hold_resume("r1", {"actor": "user"})
    assert resp2["ok"] is True and resp2.get("was_already") is True


def test_ep_resume_free_slot_immediate(env):
    """无占用 ⇒ 原即时恢复语义不变 (排队标记存在也会被兑现剥除)。"""
    led, _ = env
    led.create_team_work_run("r1", "s1", "需求")
    console.api_team_work_hold("r1", {"actor": "main"})
    led.mark_resume_queued("r1", actor="op")  # 历史存量排队
    resp = console.api_team_work_hold_resume("r1", {"actor": "user"})
    assert resp["ok"] is True and resp["status"] == "ACTIVE"
    assert "resume_queued|" not in str(led.get_team_work("r1")["hold_reason"])


# ════════════════════════════════════════════════════════════════════
# DR: close 收口点 drain (主触发) + 队顶联动
# ════════════════════════════════════════════════════════════════════
def test_dr_close_drains_queued_run(env):
    led, _ = env
    store = S.ScheduleStore()
    led.create_team_work_run("r1", "s1", "需求1")
    ta = store.create("在前任务")
    tb = store.create("被冻结任务")
    store.take_pending(tb["id"])
    store.backfill_run(tb["id"], "r1")
    console.api_team_work_hold("r1", {"actor": "main"})   # tb → hold
    led.create_team_work_run("r2", "s2", "需求2")          # 占用位
    resp = console.api_team_work_hold_resume("r1", {"actor": "user"})
    assert resp.get("queued") is True
    # 关掉 r2 ⇒ 收口点 drain 自动恢复 r1
    close = console.api_team_work_close("r2", {"operator": "op"})
    assert close["ok"] is True
    assert close["resume_drain"] is not None
    assert close["resume_drain"]["run_id"] == "r1"
    r1 = led.get_team_work("r1")
    assert r1["status"] == "ACTIVE"
    assert "resume_queued|" not in str(r1["hold_reason"])
    # 队顶联动: tb 回 pending 且 added_at = min(pending)-1 ⇒ 队首
    tb_after = store.get(tb["id"])
    assert tb_after["status"] == "pending"
    assert tb_after["added_at"] == pytest.approx(
        store.get(ta["id"])["added_at"] - 1.0)
    assert store.head_pending()["id"] == tb["id"]


def test_dr_close_without_queue_returns_none(env):
    led, _ = env
    led.create_team_work_run("r2", "s2", "需求2")
    close = console.api_team_work_close("r2", {"operator": "op"})
    assert close["ok"] is True and close["resume_drain"] is None


def test_dr_multiple_queued_drain_one_per_close(env, clock):
    """多个排队 run: 每次 close 只兑现一个 (唯一 ACTIVE 约束), 依次排队。"""
    led, _ = env
    for i in (1, 2):
        rid = f"r{i}"
        led.create_team_work_run(rid, f"s{i}", f"需求{i}")
        console.api_team_work_hold(rid, {"actor": "m"})
    led.create_team_work_run("r9", "s9", "占用")
    console.api_team_work_hold_resume("r1", {})
    console.api_team_work_hold_resume("r2", {})
    console.api_team_work_close("r9", {"operator": "op"})
    assert led.get_team_work("r1")["status"] == "ACTIVE"
    assert led.get_team_work("r2")["status"] == "HOLD"  # 仍排队
    console.api_team_work_close("r1", {"operator": "op"})
    assert led.get_team_work("r2")["status"] == "ACTIVE"  # 下一轮兑现


# ════════════════════════════════════════════════════════════════════
# RP: reaper 轮询兜底
# ════════════════════════════════════════════════════════════════════
def test_rp_reaper_drain_no_active(env):
    led, _ = env
    led.create_team_work_run("r1", "s1", "需求")
    console.api_team_work_hold("r1", {"actor": "m"})
    led.mark_resume_queued("r1", actor="op")
    results: list[dict] = []
    R._drain_resume_queued(led, results)
    assert led.get_team_work("r1")["status"] == "ACTIVE"
    assert any(x.get("trigger") == "resume_drain" and x.get("verdict") == "OK"
               for x in results)
    assert "team_work.resumed" in _events(led)


def test_rp_reaper_drain_noop_when_active_or_empty(env):
    led, _ = env
    results: list[dict] = []
    R._drain_resume_queued(led, results)          # 队列空 ⇒ no-op
    assert results == []
    led.create_team_work_run("r1", "s1", "需求1")
    led.hold_team_work("r1", reason="h", actor="m")
    led.mark_resume_queued("r1", actor="op")
    led.create_team_work_run("r2", "s2", "需求2")  # ACTIVE 占用
    R._drain_resume_queued(led, results)
    assert results == []
    assert led.get_team_work("r1")["status"] == "HOLD"


# ════════════════════════════════════════════════════════════════════
# CL: 排队中的 HOLD run 仍可 close (退出队列)
# ════════════════════════════════════════════════════════════════════
def test_cl_queued_run_closeable(env):
    led, _ = env
    led.create_team_work_run("r1", "s1", "需求")
    console.api_team_work_hold("r1", {"actor": "m"})
    led.mark_resume_queued("r1", actor="op")
    close = console.api_team_work_close("r1", {"operator": "op"})
    assert close["ok"] is True
    assert led.get_team_work("r1")["status"] in ("CLOSED", "ABORTED")
    assert led.list_resume_queued_runs() == []
