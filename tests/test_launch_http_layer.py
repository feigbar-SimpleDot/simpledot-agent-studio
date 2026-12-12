"""HTTP-layer tests for FIX-D1: launch guard slotification (issue#272).

This test suite validates that the structured 409 responses
(parallel_limit/workspace_busy) are reachable via HTTP path, not just at
the ledger layer — the core gap FIX-D1 closed (old guard 1 made the
structured mapping dead code).

Covers:
- N=1: single run semantics unchanged (zero-config compatibility)
- N=2: second launch in a different workspace succeeds (full assertion)
- N=2: third launch hits parallel_limit (top-level kind)
- Same workspace: second launch hits workspace_busy (top-level kind)
- Orphan PENDING cards: guard 2 still blocks with 409 orphan_pending_cards

Test doubles (fixture patterns copied from test_issue243_working_writer.py):
- api_dispatch stubbed (records calls, never spawns real workers)
- MW_SETTINGS → temp settings.json (max_parallel_runs per test)
- MW_SCHEDULE_DB → temp schedule.db (keeps the #242 best-effort inbox
  write away from the real /mw_data)
- MW_KANBAN_DB → empty temp kanban.db (so the #106 archived-orphan
  reconcile is a deterministic no-op instead of reading the real kanban)
- REGISTRY → minimal {"coder": ...} registry (assignee validation)
- workspace TODO.md bound to the launched card (『卡: <task_id>』 line), so
  the launch首卡 TODO 绑定校验 passes for the workspace型 tests

Product-code red line: mw/ and ui/ are NOT touched by this suite.
"""
import json
import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import mw.console as console  # noqa: E402
from mw.ledger import Ledger  # noqa: E402


# ── helpers ──────────────────────────────────────────────────────────────

def _write_todo(ws: Path, task_id: str, step_id: str):
    """Minimal TODO.md binding 『当前任务』 to the given card (launch 首卡校验)."""
    lines = ["# Team Work: fixr", "", "## 当前任务",
             f"- 步骤: {step_id}", f"- 卡: {task_id}", "- 状态: working",
             "", "---", "", "## 待执行", "(无)", ""]
    (Path(ws) / "TODO.md").write_text("\n".join(lines), encoding="utf-8")


def _write_settings(path: Path, n: int):
    path.write_text(json.dumps({"max_parallel_runs": n}), encoding="utf-8")


# ── fixtures ─────────────────────────────────────────────────────────────

@pytest.fixture
def launch_env(tmp_path, monkeypatch):
    """Full isolated environment for api_team_work_launch HTTP-layer tests.

    Returns a dict with: ledger path, db accessor, settings path, ws
    factory, dispatch call recorder.
    """
    # settings: temp settings.json, per-test max_parallel_runs
    settings_path = tmp_path / "settings.json"
    _write_settings(settings_path, 1)
    monkeypatch.setenv("MW_SETTINGS", str(settings_path))
    # ledger.py get_setting reads the module attribute, which is fixed at
    # import time (Path) — monkeypatch the attribute itself, not just env.
    import mw.settings as mw_settings
    monkeypatch.setattr(mw_settings, "SETTINGS_PATH", settings_path)
    # ops-override env must not shadow the temp file
    monkeypatch.delenv("MW_MAX_PARALLEL_RUNS", raising=False)

    # ledger: temp db injected into console module (test_issue243 pattern)
    db = str(tmp_path / "ledger.db")
    monkeypatch.setattr(console, "LEDGER_DB", db)

    # schedule db: keep #242 inbox best-effort write out of real /mw_data
    monkeypatch.setenv("MW_SCHEDULE_DB", str(tmp_path / "schedule.db"))

    # kanban db: empty temp db → #106 archived-orphan reconcile no-op
    # (deterministic; never reads the real /opt/data/kanban.db)
    monkeypatch.setenv("MW_KANBAN_DB", str(tmp_path / "kanban.db"))

    # registry: minimal stub with coder (assignee validation)
    reg = tmp_path / "registry.json"
    reg.write_text(json.dumps({"coder": {"api_url": "http://stub",
                                          "api_key": "x" * 32}}),
                   encoding="utf-8")
    monkeypatch.setattr(console, "REGISTRY", str(reg))

    # dispatch stub: record calls, never spawn (test_issue243 pattern)
    calls = []

    def _stub(payload):
        calls.append(dict(payload))
        return {"ok": True, "accepted": True, "stub": True,
                "task_id": payload.get("task_id")}

    monkeypatch.setattr(console, "api_dispatch", _stub)

    def _open_ledger():
        led = Ledger(console.LEDGER_DB)
        return led

    return {"db": db, "settings": settings_path, "calls": calls,
            "ledger": _open_ledger, "tmp": tmp_path}


def _mk_workspace(env, name: str, task_id: str, step_id: str = "s1") -> str:
    """Create a workspace dir with a TODO.md bound to task_id."""
    ws = Path(env["tmp"]) / name
    ws.mkdir(exist_ok=True)
    _write_todo(ws, task_id, step_id)
    return str(ws)


def _set_n(env, n: int):
    """Rewrite temp settings.json to max_parallel_runs=n."""
    _write_settings(Path(env["settings"]), n)


# ── tests ────────────────────────────────────────────────────────────────

def test_n1_single_run_semantics_unchanged(launch_env):
    """N=1: single run semantics unchanged (zero-config compat).

    First launch succeeds; second launch (any workspace) is rejected with
    the structured 409 kind=parallel_limit (FIX-D1: guard 1 slotified,
    conflict mapping pushed down to ledger triple-guard).
    """
    env = launch_env
    payload1 = {
        "initial_task": "task1",
        "session_id": "session1",
        "steps": [{"step_id": "s1", "title": "Step 1",
                   "task_id": "card1", "assignee": "coder"}],
    }
    resp1 = console.api_team_work_launch(payload1)
    assert resp1.get("ok") is True, f"First launch failed: {resp1}"
    assert "run_id" in resp1

    payload2 = {
        "initial_task": "task2",
        "session_id": "session2",
        "steps": [{"step_id": "s1", "title": "Step 1",
                   "task_id": "card2", "assignee": "coder"}],
    }
    resp2 = console.api_team_work_launch(payload2)
    assert resp2.get("code") == 409, f"Expected 409, got: {resp2}"
    assert resp2.get("kind") == "parallel_limit", \
        f"Expected parallel_limit, got: {resp2}"
    assert resp2.get("current_count") == 1
    assert resp2.get("max_parallel") == 1


def test_n2_different_workspace_succeeds(launch_env):
    """N=2: second launch in a DIFFERENT workspace succeeds (full assertion).

    FIX-R: the previous "Simplified" placeholder only checked
    len(actives) >= 1. Restored full assertion: two runs, two workspaces,
    both ACTIVE, distinct run_ids, both dispatched.
    """
    env = launch_env
    _set_n(env, 2)

    ws1 = _mk_workspace(env, "ws1", "card1")
    ws2 = _mk_workspace(env, "ws2", "card2")

    resp1 = console.api_team_work_launch({
        "initial_task": "task1",
        "session_id": "session1",
        "project_workspace": ws1,
        "steps": [{"step_id": "s1", "title": "Step 1",
                   "task_id": "card1", "assignee": "coder"}],
    })
    assert resp1.get("ok") is True, f"First launch failed: {resp1}"

    resp2 = console.api_team_work_launch({
        "initial_task": "task2",
        "session_id": "session2",
        "project_workspace": ws2,
        "steps": [{"step_id": "s1", "title": "Step 1",
                   "task_id": "card2", "assignee": "coder"}],
    })
    assert resp2.get("ok") is True, f"Second launch failed: {resp2}"

    run1, run2 = resp1["run_id"], resp2["run_id"]
    assert run1 != run2

    # Full assertion: exactly 2 ACTIVE runs, both workspaces occupied
    led = env["ledger"]()
    try:
        actives = led.get_active_team_runs()
        assert len(actives) == 2, \
            f"Expected 2 active runs, got {len(actives)}: {actives}"
        active_ws = {r.get("project_workspace") for r in actives}
        assert ws1 in active_ws and ws2 in active_ws, \
            f"Expected both workspaces ACTIVE, got {active_ws}"
        r1 = led.get_team_work(run1)
        r2 = led.get_team_work(run2)
        assert r1["status"] == "ACTIVE" and r2["status"] == "ACTIVE"
        assert r1["current_card_id"] == "card1"
        assert r2["current_card_id"] == "card2"
    finally:
        led.close()

    # Both dispatches happened
    assert len(env["calls"]) == 2, f"Expected 2 dispatches: {env['calls']}"
    assert {c["task_id"] for c in env["calls"]} == {"card1", "card2"}


def test_n2_third_launch_hits_parallel_limit(launch_env):
    """N=2: third launch hits parallel_limit (top-level kind).

    Set max_parallel_runs=2, launch 2 runs in distinct workspaces, third
    launch (fresh workspace) fails with parallel_limit carrying
    current_count=2 / max_parallel=2. (Distinct workspaces are required:
    two no-workspace runs would collide on the NULL empty bucket —
    single-occupancy by design, Q7.)
    """
    env = launch_env
    _set_n(env, 2)

    # Two runs in DIFFERENT workspaces (no project_workspace → both land in
    # the NULL empty bucket, which is single-occupancy by design (Q7); the
    # third-launch parallel_limit path needs distinct workspaces to pass
    # the workspace_busy guard and reach the slot check).
    ws1 = _mk_workspace(env, "ws1", "card0")
    ws2 = _mk_workspace(env, "ws2", "card1")

    resp_a = console.api_team_work_launch({
        "initial_task": "task0",
        "session_id": "session0",
        "project_workspace": ws1,
        "steps": [{"step_id": "s1", "title": "Step 1",
                   "task_id": "card0", "assignee": "coder"}],
    })
    assert resp_a.get("ok") is True, f"Launch 0 failed: {resp_a}"

    resp_b = console.api_team_work_launch({
        "initial_task": "task1",
        "session_id": "session1",
        "project_workspace": ws2,
        "steps": [{"step_id": "s1", "title": "Step 1",
                   "task_id": "card1", "assignee": "coder"}],
    })
    assert resp_b.get("ok") is True, f"Launch 1 failed: {resp_b}"

    resp3 = console.api_team_work_launch({
        "initial_task": "task2",
        "session_id": "session2",
        "project_workspace": _mk_workspace(env, "ws3", "card2"),
        "steps": [{"step_id": "s1", "title": "Step 1",
                   "task_id": "card2", "assignee": "coder"}],
    })
    assert resp3.get("code") == 409, f"Expected 409, got: {resp3}"
    assert resp3.get("kind") == "parallel_limit", \
        f"Expected parallel_limit, got: {resp3}"
    assert resp3.get("current_count") == 2
    assert resp3.get("max_parallel") == 2


def test_same_workspace_hits_workspace_busy(launch_env):
    """Same workspace: second launch hits workspace_busy (top-level kind).

    max_parallel_runs=2, launch run in ws1, then launch again in ws1 →
    409 workspace_busy carrying workspace + conflicting_run_id.
    """
    env = launch_env
    _set_n(env, 2)

    ws1 = _mk_workspace(env, "ws1", "card1")

    resp1 = console.api_team_work_launch({
        "initial_task": "task1",
        "session_id": "session1",
        "project_workspace": ws1,
        "steps": [{"step_id": "s1", "title": "Step 1",
                   "task_id": "card1", "assignee": "coder"}],
    })
    assert resp1.get("ok") is True, f"First launch failed: {resp1}"

    # Second launch in the SAME workspace (different task_id/session)
    resp2 = console.api_team_work_launch({
        "initial_task": "task2",
        "session_id": "session2",
        "project_workspace": ws1,
        "steps": [{"step_id": "s1", "title": "Step 1",
                   "task_id": "card2", "assignee": "coder"}],
    })
    assert resp2.get("code") == 409, f"Expected 409, got: {resp2}"
    assert resp2.get("kind") == "workspace_busy", \
        f"Expected workspace_busy, got: {resp2}"
    assert resp2.get("workspace") == ws1
    assert resp2.get("conflicting_run_id") == resp1["run_id"]


def test_orphan_pending_guard_still_blocks(launch_env):
    """Orphan PENDING cards: guard 2 still blocks with 409 orphan_pending_cards.

    Insert an orphan PENDING contract (team_work_run_id NULL), then any
    launch is blocked before run creation.
    """
    env = launch_env

    # Insert orphan PENDING card via put_contract (no run registration →
    # team_work_run_id stays NULL → counts as orphan).
    led = env["ledger"]()
    try:
        led.put_contract("orphan1", {"required_files": []})
    finally:
        led.close()

    resp = console.api_team_work_launch({
        "initial_task": "task1",
        "session_id": "session1",
        "steps": [{"step_id": "s1", "title": "Step 1",
                   "task_id": "card1", "assignee": "coder"}],
    })
    assert resp.get("code") == 409, f"Expected 409, got: {resp}"
    assert "blockers" in resp, f"Expected blockers, got: {resp}"
    blocker_kinds = [b["kind"] for b in resp["blockers"]]
    assert "orphan_pending_cards" in blocker_kinds, \
        f"Expected orphan_pending_cards blocker, got: {resp}"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])