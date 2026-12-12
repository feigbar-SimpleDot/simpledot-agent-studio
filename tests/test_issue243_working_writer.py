"""issue #243 守护: harvest_contracts 的 WORKING 写入方。

根因: 状态机早有 PENDING→WORKING 迁移边与 actor 白名单
(mw/ledger.py _ACTOR_POLICY: ("PENDING","WORKING"): {"harvest",
"main_correct"}), 但全仓无调用点写入 → 执行期 current_card_harvest_status
恒 PENDING。修法: api_team_work_launch / api_team_work_advance 占槽+
dispatch 成功后调 update_worker_state(task_id, "WORKING", actor="harvest")。

守护断言:
  G1 launch 成功后首卡契约状态为 WORKING (未派卡维持 PENDING)
  G2 advance 成功后下一卡契约状态为 WORKING
  G3 dispatch 失败不写 WORKING (首派失败回滚路径)
  G4 update_worker_state 抛异常时 launch/advance 主流程不受影响 (best-effort)

沿用 test_team_work_console.py / test_advance_todo_binding.py 的
fresh_ledger + stub_dispatch 模式。
跑法: .venv/bin/python -m pytest tests/test_issue243_working_writer.py -q
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import mw.console as console
from mw.ledger import Ledger


def _write_todo(ws, task_id, step_id):
    """最小 TODO.md: 『当前任务』段绑定指定卡 (advance/launch 的轮转校验)。"""
    lines = ["# Team Work: guard", "", "## 当前任务",
             f"- 步骤: {step_id}", f"- 卡: {task_id}", "- 状态: 进行中",
             "", "---", "", "## 待执行", "(无)", ""]
    (Path(ws) / "TODO.md").write_text("\n".join(lines), encoding="utf-8")


@pytest.fixture()
def env(tmp_path, monkeypatch):
    """临时 ledger/schedule db + 最小 registry + TODO workspace + dispatch 桩。"""
    monkeypatch.setenv("MW_SCHEDULE_DB", str(tmp_path / "schedule.db"))
    db = str(tmp_path / "ledger.db")
    monkeypatch.setattr(console, "LEDGER_DB", db)
    reg = tmp_path / "registry.json"
    reg.write_text(json.dumps({"coder": {"api_url": "http://stub",
                                         "api_key": "x" * 32}}))
    monkeypatch.setattr(console, "REGISTRY", str(reg))
    ws = tmp_path / "ws"
    ws.mkdir()
    calls = []

    def _stub(payload):
        calls.append(dict(payload))
        return {"ok": True, "accepted": True,
                "task_id": payload.get("task_id")}

    monkeypatch.setattr(console, "api_dispatch", _stub)
    return {"calls": calls, "ws": str(ws)}


def _launch(env, todo_card=("t_a", "a")):
    _write_todo(env["ws"], *todo_card)
    return console.api_team_work_launch({
        "initial_task": "守护任务", "session_id": "s_main",
        "project_workspace": env["ws"],
        "steps": [
            {"step_id": "a", "title": "A", "task_id": "t_a",
             "assignee": "coder"},
            {"step_id": "b", "title": "B", "task_id": "t_b",
             "assignee": "coder"},
        ],
    })


def _status(task_id):
    led = Ledger(console.LEDGER_DB)
    try:
        return led.get_contract(task_id)["harvest_status"]
    finally:
        led.close()


def _clear_slot(run_id):
    led = Ledger(console.LEDGER_DB)
    try:
        led.clear_team_work_current_card(run_id)  # 模拟首卡已结算
    finally:
        led.close()


# ── G1: launch 成功 → 首卡 WORKING ────────────────────────────────

def test_launch_success_marks_first_card_working(env):
    r = _launch(env)
    assert r.get("ok") is True, r
    assert len(env["calls"]) == 1
    assert _status("t_a") == "WORKING"
    # 第二张未派发, 维持 PENDING
    assert _status("t_b") == "PENDING"


# ── G2: advance 成功 → 下一卡 WORKING ─────────────────────────────

def test_advance_success_marks_next_card_working(env):
    r = _launch(env)
    assert r.get("ok") is True, r
    _clear_slot(r["run_id"])
    _write_todo(env["ws"], "t_b", "b")  # TODO 轮转到下一卡
    adv = console.api_team_work_advance(r["run_id"], {
        "task_id": "t_b", "target_profile": "coder", "title": "B",
        "project_workspace": env["ws"]})
    assert adv.get("ok") or adv.get("accepted"), adv
    assert _status("t_b") == "WORKING"


# ── G3: dispatch 失败不写 WORKING ─────────────────────────────────

def test_dispatch_failure_does_not_write_working(env, monkeypatch):
    def _fail(payload):
        return {"ok": False, "code": 500, "error": "stub 派发失败"}

    monkeypatch.setattr(console, "api_dispatch", _fail)
    r = _launch(env)
    assert r.get("ok") is not True
    # 首派失败走回滚 (归档), 但绝不能被写成 WORKING
    assert _status("t_a") != "WORKING"


# ── G4: WORKING 写入抛异常不阻断主流程 ────────────────────────────

def test_working_write_exception_does_not_break_launch(env, monkeypatch):
    def _boom(self, *a, **k):
        raise RuntimeError("模拟 WORKING 写入故障")

    monkeypatch.setattr(Ledger, "update_worker_state", _boom)
    r = _launch(env)
    assert r.get("ok") is True, r
    assert r.get("dispatched") == "t_a"


def test_working_write_exception_does_not_break_advance(env, monkeypatch):
    r = _launch(env)
    assert r.get("ok") is True, r
    _clear_slot(r["run_id"])
    _write_todo(env["ws"], "t_b", "b")

    def _boom(self, *a, **k):
        raise RuntimeError("模拟 WORKING 写入故障")

    monkeypatch.setattr(Ledger, "update_worker_state", _boom)
    adv = console.api_team_work_advance(r["run_id"], {
        "task_id": "t_b", "target_profile": "coder", "title": "B",
        "project_workspace": env["ws"]})
    assert adv.get("ok") or adv.get("accepted"), adv
