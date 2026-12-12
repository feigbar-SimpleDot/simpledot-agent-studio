"""tests/test_schedule_parallel.py — issue#272 C4 排期引擎槽位化守护套件。

覆盖 (对照任务书验收判据):
  P1  N=2: 两行收件箱任务可并发 running (两个不同 ws 各一 run);
      第三 pending 在倒计时层等待 (busy_reason=parallel_limit)
  P2  同 ws 第二任务不被 fire (资格过滤顺位下移, 测试实证)
  P3  run-now 满额 → 409 文案正确 (i18n 键双语存在)
  P4  main 自身 turn 不导致恒忙: 豁免签名生效
      (构造 active_agents>0 且全部为 main 自身 run turn 的场景,
       断言排期不被 gateway_busy 挡)
  P5  N=1 回归: busy_reason 判定与现状一致 (inbox_running/active_run
      归因不变, parallel_limit 不出现)
  P6  snapshot slots_used/slots_max 键
  P7  Q5: 归零一次 fire 一个 + 下一轮 tick 立即给顺位合格者重起完整表
  P8  Q7: NULL workspace 空桶口径 (空桶被占 ⇒ 空桶 pending 跳过)
  P9  Q3: max_parallel_runs 唯一读口 (无第二配置键)
  P10 settings 热生效: 改 N 后 ≤ 缓存 TTL 排期观察到新 N

跑法: pytest tests/test_schedule_parallel.py -v
"""
from __future__ import annotations

import json
import sqlite3
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mw import schedule as S  # noqa: E402


class FakeClock:
    """假时钟: 测试里手动推进, 不真等 5 分钟。"""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def make_engine(tmp_path, clock=None, n_parallel=1):
    """隔离引擎: 独立 schedule.db + ledger + 假时钟 + stub 探活 + 固定 N。

    与 tests/test_schedule_engine.py::make_engine 同构 (不真起线程不碰真网络),
    另加 max_parallel_runs 固定桩 (槽位化测试的核心变量)。
    """
    store = S.ScheduleStore(str(tmp_path / "sched.db"))
    ldb = str(tmp_path / "ledger.db")
    lc = sqlite3.connect(ldb)
    lc.execute("CREATE TABLE team_work_runs (run_id TEXT PRIMARY KEY, "
               "initiator_session TEXT, status TEXT, project_workspace TEXT)")
    lc.commit()
    lc.close()
    eng = S.ScheduleEngine(store, ledger_db=ldb,
                           clock=clock or time.time, countdown_s=300)
    eng._gateway_free = lambda: (True, None)     # 默认: gateway 空闲
    # 固定 N (绕过 settings 缓存, 测试直控)
    eng.max_parallel_runs = lambda: n_parallel
    fired = []
    eng._spawn_fire = lambda task: fired.append(task)
    return eng, fired


def add_run(eng, run_id, session, status="ACTIVE", ws=None):
    """往 ledger 插一条 run 行 (project_workspace 可空)。"""
    lc = sqlite3.connect(eng.ledger_db)
    lc.execute("INSERT INTO team_work_runs VALUES (?,?,?,?)",
               (run_id, session, status, ws))
    lc.commit()
    lc.close()


def clear_runs(eng):
    lc = sqlite3.connect(eng.ledger_db)
    lc.execute("DELETE FROM team_work_runs")
    lc.commit()
    lc.close()


# ════════════════════════════════════════════════════════════════════
# P1: N=2 双 ws 并发 + 第三任务 parallel_limit 排队
# ════════════════════════════════════════════════════════════════════

def test_n2_two_workspaces_run_concurrently(tmp_path):
    """N=2: 两个不同 workspace 的任务可并发 fire (各占一槽)。"""
    clock = FakeClock()
    eng, fired = make_engine(tmp_path, clock, n_parallel=2)
    a = eng.store.create("任务A", workspace="/ws1")
    b = eng.store.create("任务B", workspace="/ws2")
    # A 先 fire
    assert eng.store.take_pending(a["id"]) is not None
    # A running 占 1 槽, N=2 未满 ⇒ busy_reason 不是 parallel_limit
    assert eng._busy_reason() != "parallel_limit"
    # B 可 fire (第二槽)
    assert eng.store.take_pending(b["id"]) is not None
    assert len(fired) == 0  # _spawn_fire 被 stub, 这里只验 store 状态
    assert eng.store.get(a["id"])["status"] == "running"
    assert eng.store.get(b["id"])["status"] == "running"
    # 两槽已满 ⇒ busy_reason = parallel_limit (Q6 显式区分)
    assert eng._busy_reason() == "parallel_limit"
    snap = eng.snapshot()
    assert snap["busy_reason"] == "parallel_limit"
    assert snap["slots_used"] == 2
    assert snap["slots_max"] == 2


def test_n2_third_task_queues_at_countdown_layer(tmp_path):
    """N=2: 第三 pending 在倒计时层等待 (不起表), busy_reason=parallel_limit。"""
    clock = FakeClock()
    eng, fired = make_engine(tmp_path, clock, n_parallel=2)
    a = eng.store.create("A", workspace="/ws1")
    b = eng.store.create("B", workspace="/ws2")
    c = eng.store.create("C", workspace="/ws3")
    eng.store.take_pending(a["id"])
    eng.store.take_pending(b["id"])
    eng._tick()
    # 满额 ⇒ 不起表, C 排队
    assert eng.countdown_ends_at is None
    assert eng.countdown_task_id is None
    assert eng._busy_reason() == "parallel_limit"
    assert eng.store.get(c["id"])["status"] == "pending"
    # 两槽都释放 (A+B done) ⇒ C 起表
    eng.store.mark_done(a["id"])
    eng.store.mark_done(b["id"])
    eng._tick()
    assert eng.countdown_ends_at == clock.now + 300
    assert eng.countdown_task_id == c["id"]


def test_n2_run_now_rejected_when_full(tmp_path):
    """N=2 满额 ⇒ run_now 拒绝码 parallel_limit。"""
    eng, fired = make_engine(tmp_path, n_parallel=2)
    a = eng.store.create("A", workspace="/ws1")
    b = eng.store.create("B", workspace="/ws2")
    c = eng.store.create("C", workspace="/ws3")
    eng.store.take_pending(a["id"])
    eng.store.take_pending(b["id"])
    eng._tick()  # 起表 (C 是合格队首)
    ok, reason = eng.run_now()
    assert ok is False
    assert reason == "parallel_limit"
    assert fired == []


# ════════════════════════════════════════════════════════════════════
# P2: 同 ws 第二任务不被 fire (资格过滤顺位下移)
# ════════════════════════════════════════════════════════════════════

def test_same_workspace_second_task_skipped(tmp_path):
    """同 ws 已有 ACTIVE run ⇒ 该 ws 的 pending 任务资格过滤跳过。"""
    clock = FakeClock()
    eng, fired = make_engine(tmp_path, clock, n_parallel=3)
    add_run(eng, "r1", "s1", "ACTIVE", "/ws1")
    # 队首 = ws1 任务 (被占), 次队 = ws2 任务 (合格)
    a = eng.store.create("A-ws1", workspace="/ws1")
    b = eng.store.create("B-ws2", workspace="/ws2")
    eng._tick()
    # 持有者 = B (顺位下移跳过 A)
    assert eng.countdown_task_id == b["id"]
    assert eng.countdown_ends_at == clock.now + 300
    # 归零触发的是 B, 不是 A
    clock.now += 301
    eng._tick()
    assert [t["id"] for t in fired] == [b["id"]]
    assert eng.store.get(a["id"])["status"] == "pending"
    assert eng.store.get(b["id"])["status"] == "running"


def test_all_pending_ineligible_no_countdown(tmp_path):
    """全部 pending 的 ws 都被占 ⇒ 不起表, reason=workspace_busy。"""
    clock = FakeClock()
    eng, fired = make_engine(tmp_path, clock, n_parallel=3)
    add_run(eng, "r1", "s1", "ACTIVE", "/ws1")
    add_run(eng, "r2", "s2", "ACTIVE", "/ws2")
    eng.store.create("A", workspace="/ws1")
    eng.store.create("B", workspace="/ws2")
    eng._tick()
    assert eng.countdown_ends_at is None
    ok, reason = eng._condition_ok()
    assert ok is False
    assert reason == "workspace_busy"


def test_eligible_pending_order_preserved(tmp_path):
    """资格过滤保持 added_at ASC 序 (跳过不合格者, 不重排)。"""
    eng, _ = make_engine(tmp_path, n_parallel=3)
    add_run(eng, "r1", "s1", "ACTIVE", "/ws2")
    a = eng.store.create("A", workspace="/ws1")   # 合格
    b = eng.store.create("B", workspace="/ws2")   # 被占
    c = eng.store.create("C", workspace="/ws3")   # 合格
    elig = eng.eligible_pending()
    assert [t["id"] for t in elig] == [a["id"], c["id"]]
    assert eng.eligible_head()["id"] == a["id"]


# ════════════════════════════════════════════════════════════════════
# P3: run-now 满额 409 文案 (i18n 键双语存在)
# ════════════════════════════════════════════════════════════════════

def test_run_now_parallel_limit_maps_to_i18n(tmp_path, monkeypatch):
    """run-now 满额 ⇒ 409 + schedule.err_parallel_limit (双语键存在)。"""
    import mw.i18n
    monkeypatch.setenv("MW_SCHEDULE_DB", str(tmp_path / "api.db"))
    monkeypatch.setenv("MW_LEDGER_DB", str(tmp_path / "none.db"))
    monkeypatch.setattr(S, "_engine", None)
    monkeypatch.setattr(S, "_engine_path", None)
    eng = S.get_engine()
    eng._gateway_free = lambda: (True, None)
    eng._spawn_fire = lambda task: None
    eng.max_parallel_runs = lambda: 2
    # 塞满 2 槽
    a = eng.store.create("A", workspace="/ws1")
    b = eng.store.create("B", workspace="/ws2")
    eng.store.take_pending(a["id"])
    eng.store.take_pending(b["id"])
    eng.store.create("C", workspace="/ws3")
    eng._tick()  # 起表 C (合格)
    code, body = S.api_schedule_run_now()
    assert code == 409 and body["code"] == 409
    assert body["error"] == mw.i18n.t("schedule.err_parallel_limit")


def test_i18n_keys_exist_bilingual():
    """新 i18n 键双语存在且键集相等。"""
    en = json.loads((ROOT / "mw" / "i18n" / "en.json").read_text("utf-8"))
    zh = json.loads((ROOT / "mw" / "i18n" / "zh-cn.json").read_text("utf-8"))
    for k in ("schedule.err_parallel_limit", "schedule.err_workspace_busy"):
        assert k in en, f"en.json 缺 {k}"
        assert k in zh, f"zh-cn.json 缺 {k}"
        assert en[k] and zh[k], f"{k} 值为空"
    assert set(en) == set(zh)


def test_run_now_errors_mapping_complete():
    """_RUN_NOW_ERRORS 含全部新拒绝码 (parallel_limit / workspace_busy)。"""
    assert S._RUN_NOW_ERRORS["parallel_limit"] == "schedule.err_parallel_limit"
    assert S._RUN_NOW_ERRORS["workspace_busy"] == "schedule.err_workspace_busy"
    # 旧码不回归
    assert S._RUN_NOW_ERRORS["inbox_running"] == "schedule.err_run_busy"
    assert S._RUN_NOW_ERRORS["no_pending"] == "schedule.err_no_pending_task"


# ════════════════════════════════════════════════════════════════════
# P4: Q9 main 自身 run turn 豁免签名
# ════════════════════════════════════════════════════════════════════

class _FakeResp:
    """最小 urllib 响应替身。"""

    def __init__(self, payload: dict):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return json.dumps(self._payload).encode()


def _main_turn_payload(active_agents=1):
    """main 自身 turn 忙读数: active_agents>0 但 background_queues 全 0。"""
    return {"gateway_busy": True, "active_agents": active_agents,
            "readiness": {"checks": {"background_queues": {
                "active_api_runs": 0,
                "active_delegations": 0,
                "process_completions": 0}}}}


def test_q9_main_turn_exempt_not_blocked(tmp_path, monkeypatch):
    """active_agents>0 且全部为 main 自身 run turn ⇒ 排期不被 gateway_busy 挡。"""
    eng = S.ScheduleEngine(S.ScheduleStore(str(tmp_path / "sched.db")),
                           ledger_db=str(tmp_path / "ledger.db"))
    eng.store.create("A")
    monkeypatch.setattr(S, "_STALE_EXEMPT_S", 0.05)
    monkeypatch.setattr(S, "_PROBE_TTL_S", 0.01)
    monkeypatch.setattr(S.urllib.request, "urlopen",
                        lambda req, timeout=None: _FakeResp(_main_turn_payload()))
    # main session 租约 (conversation_id 以 agent:main 开头)
    monkeypatch.setattr(eng, "_live_main_turn_leases",
                        lambda: [("agent:main:api_server:dm:chat1", "holder1")])
    # 第一次探活: 冻结未达阈值 ⇒ 仍判忙
    free, reason = eng._gateway_free()
    assert free is False and reason == "gateway_busy"
    time.sleep(0.07)  # 越过 _STALE_EXEMPT_S
    free, reason = eng._gateway_free()
    assert free is True and reason is None, \
        f"main-turn 豁免后应放行, 实得 {free, reason}"
    # 排期条件不再被 gateway_busy 挡
    ok, r = eng._condition_ok()
    assert ok is True and r is None


def test_q9_real_worker_turn_not_exempt(tmp_path, monkeypatch):
    """租约含非 main session (真实 worker turn) ⇒ 不豁免, 维持判忙。"""
    eng = S.ScheduleEngine(S.ScheduleStore(str(tmp_path / "sched.db")),
                           ledger_db=str(tmp_path / "ledger.db"))
    eng.store.create("A")
    monkeypatch.setattr(S, "_STALE_EXEMPT_S", 0.05)
    monkeypatch.setattr(S, "_PROBE_TTL_S", 0.01)
    monkeypatch.setattr(S.urllib.request, "urlopen",
                        lambda req, timeout=None: _FakeResp(_main_turn_payload()))
    monkeypatch.setattr(eng, "_live_main_turn_leases",
                        lambda: [("agent:main:api_server:dm:chat1", "h1"),
                                 ("agent:coder:api_server:dm:chat2", "h2")])
    eng._gateway_free()
    time.sleep(0.07)
    free, reason = eng._gateway_free()
    assert free is False and reason == "gateway_busy", \
        "含非 main 租约 ⇒ 真实 worker 忙, 不得豁免"


def test_q9_no_lease_not_exempt_via_main_path(tmp_path, monkeypatch):
    """零租约 ⇒ main-turn 豁免不走 (那是 #241 泄漏豁免的领地)。"""
    eng = S.ScheduleEngine(S.ScheduleStore(str(tmp_path / "sched.db")),
                           ledger_db=str(tmp_path / "ledger.db"))
    eng.store.create("A")
    monkeypatch.setattr(S, "_STALE_EXEMPT_S", 0.05)
    monkeypatch.setattr(S, "_PROBE_TTL_S", 0.01)
    monkeypatch.setattr(S.urllib.request, "urlopen",
                        lambda req, timeout=None: _FakeResp(_main_turn_payload()))
    monkeypatch.setattr(eng, "_live_main_turn_leases", lambda: [])
    # #241 泄漏豁免也不走 (S2 要求零租约, 但 S1 签名 active_agents!=0 不匹配)
    eng._gateway_free()
    time.sleep(0.07)
    free, reason = eng._gateway_free()
    assert free is False and reason == "gateway_busy", \
        "零租约 + 非泄漏签名 ⇒ 两条豁免都不走, 维持判忙"


def test_q9_delegation_present_not_exempt(tmp_path, monkeypatch):
    """有 active_delegations ⇒ E2 拦下, 不豁免。"""
    eng = S.ScheduleEngine(S.ScheduleStore(str(tmp_path / "sched.db")),
                           ledger_db=str(tmp_path / "ledger.db"))
    eng.store.create("A")
    monkeypatch.setattr(S, "_STALE_EXEMPT_S", 0.05)
    monkeypatch.setattr(S, "_PROBE_TTL_S", 0.01)
    p = _main_turn_payload()
    p["readiness"]["checks"]["background_queues"]["active_delegations"] = 1
    monkeypatch.setattr(S.urllib.request, "urlopen",
                        lambda req, timeout=None: _FakeResp(p))
    monkeypatch.setattr(eng, "_live_main_turn_leases",
                        lambda: [("agent:main:api_server:dm:chat1", "h1")])
    eng._gateway_free()
    time.sleep(0.07)
    free, reason = eng._gateway_free()
    assert free is False and reason == "gateway_busy", \
        "delegation 在场 ⇒ 真实后台工作, 不得豁免"


# ════════════════════════════════════════════════════════════════════
# P5: N=1 回归 (busy_reason 判定与现状一致)
# ════════════════════════════════════════════════════════════════════

def test_n1_regression_inbox_running(tmp_path):
    """N=1: running 行存在 ⇒ inbox_running (不是 parallel_limit)。"""
    eng, _ = make_engine(tmp_path, n_parallel=1)
    a = eng.store.create("A")
    eng.store.take_pending(a["id"])
    assert eng._busy_reason() == "inbox_running"
    assert eng._busy_reason() != "parallel_limit"


def test_n1_regression_active_run(tmp_path):
    """N=1: ACTIVE run 存在 ⇒ active_run (不是 parallel_limit)。"""
    eng, _ = make_engine(tmp_path, n_parallel=1)
    add_run(eng, "r1", "s1", "ACTIVE", "/ws1")
    eng.store.create("A")
    assert eng._busy_reason() == "active_run"
    assert eng._busy_reason() != "parallel_limit"


def test_n1_no_parallel_limit_never_appears(tmp_path):
    """N=1: parallel_limit 永不出现 (任何占用形态)。"""
    eng, _ = make_engine(tmp_path, n_parallel=1)
    # 无占用 ⇒ None
    eng.store.create("A")
    assert eng._busy_reason() is None
    # ACTIVE run ⇒ active_run (先测这个, 因为 take_pending 会引入 running 行)
    add_run(eng, "r1", "s1", "ACTIVE", "/ws1")
    assert eng._busy_reason() == "active_run"
    assert eng._busy_reason() != "parallel_limit"
    # running 行 ⇒ inbox_running (先于 active_run)
    clear_runs(eng)
    b = eng.store.create("B")
    eng.store.take_pending(b["id"])
    assert eng._busy_reason() == "inbox_running"
    # gateway 忙 ⇒ gateway_busy
    eng.store.mark_done(b["id"])
    eng._gateway_free = lambda: (False, "gateway_busy")
    assert eng._busy_reason() == "gateway_busy"


# ════════════════════════════════════════════════════════════════════
# P6: snapshot slots 键
# ════════════════════════════════════════════════════════════════════

def test_snapshot_slots_keys(tmp_path):
    """snapshot 含 slots_used/slots_max, 值正确。"""
    eng, _ = make_engine(tmp_path, n_parallel=3)
    snap = eng.snapshot()
    assert "slots_used" in snap and "slots_max" in snap
    assert snap["slots_max"] == 3
    assert snap["slots_used"] == 0
    # 塞 1 槽
    add_run(eng, "r1", "s1", "ACTIVE", "/ws1")
    snap = eng.snapshot()
    assert snap["slots_used"] == 1
    assert snap["slots_max"] == 3


def test_snapshot_slots_used_counts_running_rows(tmp_path):
    """slots_used = max(ACTIVE run 数, inbox running 行数)。"""
    eng, _ = make_engine(tmp_path, n_parallel=5)
    a = eng.store.create("A")
    eng.store.take_pending(a["id"])
    snap = eng.snapshot()
    assert snap["slots_used"] == 1  # running 行占 1 槽
    # 加 ACTIVE run (同一任务的两阶段 ⇒ 不双计)
    add_run(eng, "r1", "s1", "ACTIVE", "/ws1")
    snap = eng.snapshot()
    assert snap["slots_used"] == 1  # max(1,1)=1, 不双计


# ════════════════════════════════════════════════════════════════════
# P7: Q5 归零一次 fire 一个 + 立即重起表
# ════════════════════════════════════════════════════════════════════

def test_q5_fire_one_then_rearm(tmp_path):
    """N=3, 3 任务: 归零 fire 第一个, 下一轮 tick 给第二个起完整新表。"""
    clock = FakeClock()
    eng, fired = make_engine(tmp_path, clock, n_parallel=3)
    a = eng.store.create("A", workspace="/ws1")
    b = eng.store.create("B", workspace="/ws2")
    c = eng.store.create("C", workspace="/ws3")
    eng._tick()
    assert eng.countdown_task_id == a["id"]
    clock.now += 301
    eng._tick()  # 归零 fire A
    assert [t["id"] for t in fired] == [a["id"]]
    assert eng.countdown_ends_at is None  # fire 后清单槽
    # 下一轮 tick: B 起完整新表 (不填满是, 一次一个)
    eng._tick()
    assert eng.countdown_task_id == b["id"]
    assert eng.countdown_ends_at == clock.now + 300
    # 再归零 ⇒ fire B, C 起表
    clock.now += 301
    eng._tick()
    assert [t["id"] for t in fired] == [a["id"], b["id"]]
    eng._tick()
    assert eng.countdown_task_id == c["id"]


# ════════════════════════════════════════════════════════════════════
# P8: Q7 空桶口径
# ════════════════════════════════════════════════════════════════════

def test_q7_null_workspace_empty_bucket(tmp_path):
    """NULL workspace 归空桶: 空桶被占 ⇒ 空桶 pending 跳过。"""
    eng, _ = make_engine(tmp_path, n_parallel=3)
    # ACTIVE run 无 workspace (NULL ⇒ 空桶 '')
    add_run(eng, "r1", "s1", "ACTIVE", None)
    # pending 也无 workspace (空桶) ⇒ 被占, 跳过
    a = eng.store.create("A")  # workspace="" (DEFAULT)
    assert eng.active_run_workspaces() == {""}
    assert eng.eligible_pending() == []
    assert eng.eligible_head() is None
    # 有 workspace 的 pending ⇒ 合格
    b = eng.store.create("B", workspace="/ws2")
    assert [t["id"] for t in eng.eligible_pending()] == [b["id"]]


def test_q7_empty_string_workspace_same_bucket(tmp_path):
    """空字符串 workspace 与 NULL 同桶。"""
    eng, _ = make_engine(tmp_path, n_parallel=3)
    add_run(eng, "r1", "s1", "ACTIVE", "")
    assert eng.active_run_workspaces() == {""}
    a = eng.store.create("A")  # workspace=""
    assert eng.eligible_pending() == []


# ════════════════════════════════════════════════════════════════════
# P9: Q3 唯一读口
# ════════════════════════════════════════════════════════════════════

def test_q3_single_setting_key(tmp_path, monkeypatch):
    """max_parallel_runs 是唯一额度读口 (无第二配置键)。"""
    # settings.get_setting 只读一个键
    import mw.settings
    # SETTINGS_PATH 在 import 时定格 ⇒ monkeypatch 模块属性而非 env
    monkeypatch.setattr(mw.settings, "SETTINGS_PATH",
                        Path(tmp_path) / "settings.json")
    (tmp_path / "settings.json").write_text(json.dumps({"max_parallel_runs": 4}))
    assert mw.settings.get_setting("max_parallel_runs", 1) == 4
    # 引擎 max_parallel_runs() 经缓存读到同值
    eng = S.ScheduleEngine(S.ScheduleStore(str(tmp_path / "sched.db")),
                           ledger_db=str(tmp_path / "ledger.db"))
    # 清缓存让新值生效
    eng._settings_cache = (0.0, 1)
    assert eng.max_parallel_runs() == 4


def test_q3_settings_fallback_default_1(tmp_path, monkeypatch):
    """settings 缺失 ⇒ 缺省 1 (Q1 零配置升级)。"""
    import mw.settings
    monkeypatch.setattr(mw.settings, "SETTINGS_PATH",
                        Path(tmp_path) / "nonexistent.json")
    monkeypatch.delenv("MW_MAX_PARALLEL_RUNS", raising=False)
    assert mw.settings.get_setting("max_parallel_runs", 1) == 1


# ════════════════════════════════════════════════════════════════════
# P10: settings 热生效
# ════════════════════════════════════════════════════════════════════

def test_settings_hot_reload(tmp_path, monkeypatch):
    """改 settings.json 后 ≤ TTL 排期观察到新 N (热生效, 无需重启)。"""
    import mw.settings
    settings_file = tmp_path / "settings.json"
    monkeypatch.setattr(mw.settings, "SETTINGS_PATH", settings_file)
    settings_file.write_text(json.dumps({"max_parallel_runs": 2}))
    eng = S.ScheduleEngine(S.ScheduleStore(str(tmp_path / "sched.db")),
                           ledger_db=str(tmp_path / "ledger.db"))
    assert eng.max_parallel_runs() == 2
    # 改配置
    settings_file.write_text(json.dumps({"max_parallel_runs": 5}))
    # 缓存内 ⇒ 旧值
    assert eng.max_parallel_runs() == 2
    # 清缓存模拟 TTL 过期 ⇒ 新值
    eng._settings_cache = (0.0, 1)
    assert eng.max_parallel_runs() == 5


def test_settings_invalid_value_clamped(tmp_path, monkeypatch):
    """N < 1 ⇒ 钳到 1 (fail-safe 向现状收敛)。"""
    import mw.settings
    settings_file = tmp_path / "settings.json"
    monkeypatch.setattr(mw.settings, "SETTINGS_PATH", settings_file)
    settings_file.write_text(json.dumps({"max_parallel_runs": 0}))
    eng = S.ScheduleEngine(S.ScheduleStore(str(tmp_path / "sched.db")),
                           ledger_db=str(tmp_path / "ledger.db"))
    assert eng.max_parallel_runs() == 1
