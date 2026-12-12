"""notify-plugin runner 端到端测试(临时 state.db + fake classifier/composer):
首轮基线(C1)、增量不重不漏+重启(C2)、>20 顺延(C3)、判定失败游标不推进(D6)、
命中才调 LLM(E1)、一条消息至多一通知(D4)、降级(E5)。"""
from __future__ import annotations

import json
import logging
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import notify.runner as runner  # noqa: E402
from notify.classifier import Backoff, Verdict  # noqa: E402
from notify.config import NotifyConfig  # noqa: E402

DDL = """CREATE TABLE messages (
  id INTEGER PRIMARY KEY, session_id TEXT, role TEXT, content TEXT,
  timestamp REAL, active INTEGER DEFAULT 1, compacted INTEGER DEFAULT 0,
  _compressed_summary INTEGER DEFAULT 0)"""

_SILENT = logging.getLogger("notify-test")
_SILENT.addHandler(logging.NullHandler())
_SILENT.propagate = False


class Env:
    """with 块: 注入 tmp state.db/state file/endpoint, 还原 env。"""
    def __init__(self, d):
        self.d = Path(d)
        self.db = self.d / "state.db"
        self.state = self.d / "notify_state.json"
        c = sqlite3.connect(self.db)
        c.execute(DDL)
        c.commit()
        c.close()

    def insert(self, *rows):
        c = sqlite3.connect(self.db)
        for r in rows:
            c.execute("INSERT INTO messages (id, session_id, role, content,"
                      " timestamp) VALUES (?,?,?,?,1.0)", r)
        c.commit()
        c.close()

    def cursor(self):
        try:
            return json.loads(self.state.read_text())["cursor"]
        except Exception:
            return None


def _patcher(env):
    from unittest import mock
    return mock.patch.multiple(
        "notify.config",
        state_db_path=lambda: str(env.db),
        state_file_path=lambda: str(env.state),
        model_endpoint=lambda: ("http://fake/v1", "k", "main-model"))


class FakeChannel:
    name = "fake"
    def __init__(self):
        self.sent = []
    def send(self, n):
        self.sent.append(n)


def _cycle(env, classifier, compose=None, channels=None):
    from unittest import mock
    compose = compose or (lambda m, v, ctx, cfg, ep: "MD正文")
    with _patcher(env):
        runner._BACKOFF = Backoff()
        return runner.run_cycle(NotifyConfig(), classifier=classifier,
                                 compose=compose,
                                 channels=channels or [FakeChannel()],
                                 log=_SILENT)


def test_first_cycle_baseline_no_replay():
    with tempfile.TemporaryDirectory() as d:
        env = Env(d)
        env.insert((1, "s", "assistant", "历史任务报告"), (2, "s", "assistant", "历史澄清"))
        judged = []
        st = _cycle(env, lambda c, cfg, ep: judged.append(c) or Verdict("NONE", 0.9))
        assert judged == []                      # C1: 首轮不回放
        assert env.cursor() == 2
        assert st.skipped == "baseline"


def test_incremental_no_dup_no_miss_with_restart():
    with tempfile.TemporaryDirectory() as d:
        env = Env(d)
        _cycle(env, lambda c, cfg, ep: Verdict("NONE", 0.9))  # 建基线
        env.insert((10, "s", "assistant", "报告A"), (11, "s", "assistant", "报告B"))
        judged = []
        _cycle(env, lambda c, cfg, ep: judged.append(c) or Verdict("NONE", 0.9))
        assert len(judged) == 2 and env.cursor() == 11
        env.insert((12, "s", "assistant", "报告C"))
        # 模拟重启: 新 runner 状态, 游标从文件恢复
        judged2 = []
        _cycle(env, lambda c, cfg, ep: judged2.append(c) or Verdict("NONE", 0.9))
        assert judged2 == ["报告C"]              # C2: 不重不漏
        assert env.cursor() == 12


def test_batch_limit_defers_backlog():
    with tempfile.TemporaryDirectory() as d:
        env = Env(d)
        _cycle(env, lambda c, cfg, ep: Verdict("NONE", 0.9))
        env.insert(*[(100 + i, "s", "assistant", f"消息{i}") for i in range(25)])
        st1 = _cycle(env, lambda c, cfg, ep: Verdict("NONE", 0.9))
        assert st1.scanned == 20 and env.cursor() == 119   # C3: 每轮 ≤20
        st2 = _cycle(env, lambda c, cfg, ep: Verdict("NONE", 0.9))
        assert st2.scanned == 5 and env.cursor() == 124    # 剩余顺延完


def test_judge_error_freezes_cursor_and_backoff():
    with tempfile.TemporaryDirectory() as d:
        env = Env(d)
        _cycle(env, lambda c, cfg, ep: Verdict("NONE", 0.9))
        env.insert((50, "s", "assistant", "待判"), (51, "s", "assistant", "待判2"))
        st = _cycle(env, lambda c, cfg, ep: Verdict(error="timeout"))
        assert st.failed == 1 and st.notified == 0
        assert (env.cursor() or 0) < 50  # 游标冻结在失败消息之前
        # 恢复后补判
        st2 = _cycle(env, lambda c, cfg, ep: Verdict("task_report", 0.9))
        assert st2.notified == 2


def test_below_gate_and_none_advance_cursor_no_notify():
    with tempfile.TemporaryDirectory() as d:
        env = Env(d)
        _cycle(env, lambda c, cfg, ep: Verdict("NONE", 0.9))
        env.insert((60, "s", "assistant", "低置信"), (61, "s", "assistant", "无类"))
        ch = FakeChannel()
        st = _cycle(env, lambda c, cfg, ep: (Verdict("summary", 0.42)
                                             if c == "低置信" else Verdict("NONE", 0.9)),
                    channels=[ch])
        assert st.below_gate == 1 and st.notified == 0
        assert ch.sent == [] and env.cursor() == 61


def test_v2_zero_confidence_hit_still_notifies():
    # 容错语义: 命中恒 conf=0.0(响应缺 logprobs 降级)时视为无置信信息,
    # 门控以 category 为准, 非 NONE 即通知(否则端点异常将永不通知)。
    with tempfile.TemporaryDirectory() as d:
        env = Env(d)
        _cycle(env, lambda c, cfg, ep: Verdict("NONE", 0.9))
        env.insert((70, "s", "assistant", "t_aaaaaaaa 报告"))
        ch = FakeChannel()
        st = _cycle(env, lambda c, cfg, ep: Verdict("task_report", 0.0),
                    channels=[ch])
        assert st.notified == 1 and st.below_gate == 0
        assert len(ch.sent) == 1 and env.cursor() == 70


def test_d1_restored_confidence_gate_suppresses_low_conf_hit():
    # D-1 守护: logprobs 恢复后命中带真实置信度, conf<threshold(0.6) 的
    # 低置信误判走 below_gate 不通知、游标照常推进。
    with tempfile.TemporaryDirectory() as d:
        env = Env(d)
        _cycle(env, lambda c, cfg, ep: Verdict("NONE", 0.9))
        env.insert((72, "s", "assistant", "旁白碎片"))
        ch = FakeChannel()
        st = _cycle(env, lambda c, cfg, ep: Verdict("summary", 0.41),
                    channels=[ch])
        assert st.below_gate == 1 and st.notified == 0
        assert ch.sent == [] and env.cursor() == 72


def test_only_hits_call_llm_and_at_most_one_notification():
    with tempfile.TemporaryDirectory() as d:
        env = Env(d)
        _cycle(env, lambda c, cfg, ep: Verdict("NONE", 0.9))
        env.insert((70, "s", "assistant", "不通知"), (71, "s", "assistant", "t_aaaaaaaa 报告"))
        llm_calls = []
        def compose(m, v, ctx, cfg, ep):
            llm_calls.append(m)
            return "MD"
        ch = FakeChannel()
        st = _cycle(env, lambda c, cfg, ep: (Verdict("task_report", 0.95)
                                             if "报告" in c else Verdict("NONE", 0.9)),
                    compose=compose, channels=[ch])
        assert llm_calls == ["t_aaaaaaaa 报告"]   # E1: 命中才调 LLM
        assert st.notified == 1 and len(ch.sent) == 1  # D4: 至多一通知
        assert ch.sent[0].task_ref == "t_aaaaaaaa"


def test_compose_failure_degrades_but_advances():
    with tempfile.TemporaryDirectory() as d:
        env = Env(d)
        _cycle(env, lambda c, cfg, ep: Verdict("NONE", 0.9))
        env.insert((80, "s", "assistant", "t_bbbbbbbb 报告"))
        from notify.composer import ComposeError
        def boom(*a, **k):
            raise ComposeError("llm down")
        ch = FakeChannel()
        st = _cycle(env, lambda c, cfg, ep: Verdict("task_report", 0.9),
                    compose=boom, channels=[ch])
        assert st.notified == 1 and len(ch.sent) == 1   # E5: 降级仍通知
        assert "降级" in ch.sent[0].markdown
        assert env.cursor() == 80                        # 游标照常推进


def test_endpoint_unresolved_skips_cycle():
    from unittest import mock
    with tempfile.TemporaryDirectory() as d:
        env = Env(d)
        with mock.patch.multiple("notify.config",
                                 state_db_path=lambda: str(env.db),
                                 state_file_path=lambda: str(env.state),
                                 model_endpoint=lambda: None):
            st = runner.run_cycle(NotifyConfig(),
                                  classifier=lambda *a: Verdict("NONE", 1.0),
                                  channels=[], log=_SILENT)
            assert "unresolved" in st.skipped


def test_loop_cycles_when_config_loads():
    # PLUGIN-ARCH §4.2: 激活权在 enabled.json (loader 决定是否拉起本进程),
    # 进程内无开关分支 — loop() 每 tick 读配置即跑 cycle (interval 到点)。
    calls = []
    import notify.runner as r
    slept = []
    def cfg_loader():
        return NotifyConfig()
    def fake_sleep(s):
        slept.append(s)
        if len(slept) >= 3:
            raise KeyboardInterrupt
    orig = r.run_cycle
    r.run_cycle = lambda cfg: calls.append(cfg)
    try:
        try:
            r.loop(cfg_loader, sleep=fake_sleep)
        except KeyboardInterrupt:
            pass
    finally:
        r.run_cycle = orig
    assert len(calls) >= 1 and len(slept) >= 3


def test_state_write_failure_stops_cycle_no_notify():
    # S-1: 游标文件写失败 ⇒ 本轮不推进不通知(PLAN §11)
    from unittest import mock
    with tempfile.TemporaryDirectory() as d:
        env = Env(d)
        _cycle(env, lambda c, cfg, ep: Verdict("NONE", 0.9))  # 建基线
        env.insert((200, "s", "assistant", "报告消息"))
        ch = FakeChannel()
        with _patcher(env), mock.patch("notify.state.save_cursor",
                                       side_effect=OSError("read-only fs")):
            runner._BACKOFF = Backoff()
            st = runner.run_cycle(NotifyConfig(),
                                  classifier=lambda c, cfg, ep: Verdict("task_report", 0.9),
                                  compose=lambda *a: "MD",
                                  channels=[ch], log=_SILENT)
        assert ch.sent == []            # 不通知
        assert "state write failed" in st.skipped
        assert env.cursor() != 200      # 磁盘游标未推进
        assert st.notified == 0          # 无通知发出


def test_gather_context_receives_workspace_param():
    # S-7: runner 把已解析 workspace 传入 gather_context(不重复查 ledger)
    from unittest import mock
    with tempfile.TemporaryDirectory() as d:
        env = Env(d)
        _cycle(env, lambda c, cfg, ep: Verdict("NONE", 0.9))
        env.insert((300, "s", "assistant", "t_aaaaaaaa 报告"))
        seen = {}
        def spy_ctx(message, category, workspace=None):
            seen["workspace"] = workspace
            return []
        with _patcher(env), mock.patch("notify.composer.gather_context",
                                       side_effect=spy_ctx), \
             mock.patch("notify.composer.workspace_for_task",
                        return_value="/share_workspace/wsX"):
            runner._BACKOFF = Backoff()
            runner.run_cycle(NotifyConfig(),
                             classifier=lambda c, cfg, ep: Verdict("task_report", 0.9),
                             compose=lambda *a: "MD",
                             channels=[FakeChannel()], log=_SILENT)
        assert seen.get("workspace") == "/share_workspace/wsX"
