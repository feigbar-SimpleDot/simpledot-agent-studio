"""notify-plugin composer 测试: 路径提取、ledger 只读解析、预算截断、
`..` 穿透拒绝; 降级最小通知(E5)。"""
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import notify.composer as cp  # noqa: E402
from notify.classifier import Verdict  # noqa: E402


def test_extract_refs():
    tid, paths = cp.extract_refs(
        "任务 t_9ba2c1d0 结算, 产物见 /share_workspace/projects/p1/docs/AC.md")
    assert tid == "t_9ba2c1d0"
    assert paths == ["/share_workspace/projects/p1/docs/AC.md"]
    tid2, paths2 = cp.extract_refs("没有标识的消息")
    assert tid2 is None and paths2 == []


def test_workspace_lookup_via_ledger(tmp_path=None):
    with tempfile.TemporaryDirectory() as d:
        ledger = Path(d) / "ledger.db"
        c = sqlite3.connect(ledger)
        c.execute("CREATE TABLE task_sessions (task_id TEXT PRIMARY KEY,"
                  " workspace TEXT)")
        c.execute("INSERT INTO task_sessions VALUES ('t_aaaaaaaa', '/share_workspace/ws1')")
        c.commit()
        c.close()
        with mock.patch("notify.config.ledger_db_path", return_value=str(ledger)):
            assert cp.workspace_for_task("t_aaaaaaaa") == "/share_workspace/ws1"
            assert cp.workspace_for_task("t_bbbbbbbb") is None
            assert cp.workspace_for_task(None) is None


def test_safe_read_rejects_traversal():
    assert cp._safe_read("/etc/passwd") is None
    assert cp._safe_read("/share_workspace/../etc/passwd") is None
    assert cp._safe_read("relative/path.md") is None


def test_gather_context_budget_and_prefix(tmp_path=None):
    with tempfile.TemporaryDirectory() as d:
        ws = Path(d) / "ws"
        ws.mkdir()
        (ws / "TODO.md").write_text("x" * 10000, encoding="utf-8")
        (ws / "AC.md").write_text("验收标准内容", encoding="utf-8")
        # 用真实 workspace 路径但前缀不在 /share_workspace ⇒ 全拒
        with mock.patch.object(cp, "workspace_for_task", return_value=str(ws)):
            ctx = cp.gather_context("t_aaaaaaaa 完成, 见 AC.md", "task_report")
            assert ctx == []  # realpath 前缀守卫: tmp 路径不在允许前缀内
        # 允许前缀内: monkeypatch 前缀后验证截断
        with mock.patch.object(cp, "ALLOWED_PREFIX", d + "/"), \
             mock.patch.object(cp, "workspace_for_task", return_value=str(ws)):
            ctx = cp.gather_context("t_aaaaaaaa 完成, 见 AC.md", "task_report")
            paths = [p for p, _ in ctx]
            assert any(p.endswith("TODO.md") for p in paths)
            for _, excerpt in ctx:
                assert len(excerpt) <= cp.PER_FILE_BYTES
            assert len(ctx) <= cp.MAX_FILES


def test_clarification_pulls_clarify_json(tmp_path=None):
    with tempfile.TemporaryDirectory() as d:
        ws = Path(d) / "ws"
        (ws / ".tasks" / "t_aaaaaaaa").mkdir(parents=True)
        (ws / ".clarify.json").write_text(json.dumps({"question": "选A还是B"}),
                                          encoding="utf-8")
        with mock.patch.object(cp, "ALLOWED_PREFIX", d + "/"), \
             mock.patch.object(cp, "workspace_for_task", return_value=str(ws)):
            ctx = cp.gather_context("t_aaaaaaaa 需要澄清", "clarification")
            assert any(p.endswith(".clarify.json") for p, _ in ctx)


def test_compose_markdown_single_call():
    calls = []
    def fake_post(base, key, model, prompt, timeout):
        calls.append((base, model, prompt, timeout))
        return "  【任务报告】完成(t_aaaaaaaa)\n摘要: ok  "
    with mock.patch.object(cp, "_post_chat", side_effect=fake_post):
        from notify.config import NotifyConfig
        out = cp.compose_markdown("t_aaaaaaaa 完成", Verdict("task_report", 0.9),
                                  [("/share_workspace/x/TODO.md", "内容")],
                                  NotifyConfig(), ("http://b/v1", "k", "main-model"))
        assert out.startswith("【任务报告】") and out.endswith("摘要: ok")
        assert len(calls) == 1
        assert calls[0][1] == "main-model"  # llm_model 空 ⇒ config.yaml 主模型
        assert calls[0][3] == cp.COMPOSE_TIMEOUT_S


def test_compose_failure_raises():
    with mock.patch.object(cp, "_post_chat", side_effect=cp.ComposeError("boom")):
        from notify.config import NotifyConfig
        try:
            cp.compose_markdown("x", Verdict("summary", 0.9), [],
                                NotifyConfig(), ("http://b/v1", "k", "m"))
            assert False
        except cp.ComposeError:
            pass


def test_minimal_notification_has_pointers():
    md = cp.minimal_notification("严重错误: worker 挂了 " + "长" * 600,
                                 Verdict("critical_error", 0.9),
                                 task_ref="t_aaaaaaaa", session_id="s1",
                                 msg_id=42, workspace="/share_workspace/ws")
    assert "严重错误" in md and "msg_id=42" in md and "s1" in md
    assert "/share_workspace/ws" in md
    assert len(md) < 1500  # 有界
