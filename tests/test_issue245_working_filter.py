"""issue #245 守护: current_card_contract 结算过滤必须含 WORKING。

根因: issue #243 让 launch/advance dispatch 成功后把 harvest_status 写
WORKING (mw/console.py _mark_card_working), 但 reaper 唯一结算入口
`Ledger.current_card_contract` 的 SQL 过滤仍是
IN ('PENDING','ERROR','BLOCKED') 不含 WORKING ⇒ 每张完工卡永不收割,
current_card_id 永不清, advance 409, 链死锁。

修法 (issue #245 建议方案1): 过滤加入 'WORKING' ——
IN ('PENDING','WORKING','ERROR','BLOCKED')。状态机 WORKING→HARVESTED
迁移边与 actor 白名单早已存在, 只差这个查询过滤。

守护断言 (全部真 raise, 禁 print):
  A1 正向对照: PENDING 当前卡命中 (防「查不到任何行」恒绿);
  A2 主体: WORKING 当前卡必须被 current_card_contract 命中
     ★ 变异反证 MV-245-A: 从 IN 子句删掉 'WORKING' ⇒ 本用例必红;
       复原后转绿。变异只动被测代码、不动本文件。
  A3 终态 (HARVESTED/CANCELLED/ARCHIVED) 不被命中 (防过滤扩过头);
  A4 非本 run 卡不被命中 (跨 run 隔离, 含 WORKING 态);
  A5 空参守卫: 任一参数为空 ⇒ None。

状态一律经 update_worker_state 的合法迁移 + actor 白名单设置
(与 tests/test_issue140_current_card_contract.py 同纪律), 顺带证明
该状态在真实状态机里可达。

跑法: .venv/bin/python -m pytest tests/test_issue245_working_filter.py -q
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mw.ledger import Ledger  # noqa: E402

RUN_ID = "r245"
OTHER_RUN_ID = "r245_other"
TASK_ID = "t245"

# harvest_status → 从 PENDING 直达该态的合法 actor (取自 _ACTOR_POLICY)。
# 走真实状态机而非裸 UPDATE: 测试同时验证「该态可达」。
REACH_FROM_PENDING = {
    "PENDING": None,          # put_contract 落库即 PENDING
    "WORKING": "harvest",     # issue #243 写入方同款 actor
    "HARVESTED": "harvest",
    "CANCELLED": "operator",
    "ARCHIVED": "operator",
}
TERMINAL = ("HARVESTED", "CANCELLED", "ARCHIVED")


def _make_ledger(tmp_path: Path, run_id: str = RUN_ID) -> Ledger:
    """建 run + 契约 + 登记到 run 名下 + 占槽 (reaper 结算入口的前置三件套)。"""
    led = Ledger(str(tmp_path / "ledger.db"))
    led.create_team_work_run(run_id, "sid_main_245", "需求")
    led.put_contract(TASK_ID, {"required_files": [], "timeout_seconds": 60})
    led.register_team_work_card(run_id, TASK_ID)
    led.set_team_work_current_card(run_id, TASK_ID)
    return led


def _status_of(led: Ledger) -> str:
    """直读 harvest_status 列 (只读断言用, 不引入生产 API)。"""
    row = led.conn.execute(
        "SELECT harvest_status FROM harvest_contracts WHERE task_id=?",
        (TASK_ID,)).fetchone()
    return row["harvest_status"] if row else ""


def _to_status(led: Ledger, status: str) -> None:
    """经合法迁移把卡推到目标 harvest_status (非法迁移会 raise, 测试即红)。"""
    actor = REACH_FROM_PENDING[status]
    if actor is None:
        assert _status_of(led) == "PENDING"
        return
    assert status in Ledger._STATE_TRANSITIONS, f"未知状态 {status}"
    assert status in Ledger._STATE_TRANSITIONS["PENDING"], \
        f"PENDING → {status} 不是合法迁移边"
    led.update_worker_state(TASK_ID, status, actor=actor, reason="issue245 测试")
    assert _status_of(led) == status


# ---------------------------------------------------------------- A1 正向对照
def test_pending_card_still_settleable(tmp_path):
    """正向对照 (防恒绿): PENDING ⇒ 返回行。

    没有这条, 后面所有「返回 None」的断言都可能只是「根本没查到任何行」。
    """
    led = _make_ledger(tmp_path)
    row = led.current_card_contract(RUN_ID, TASK_ID)
    assert row is not None, "PENDING 卡必须落在结算面上"
    assert row["task_id"] == TASK_ID
    assert row["harvest_status"] == "PENDING"


# ---------------------------------------------------------------- A2 主体
def test_working_card_is_settleable(tmp_path):
    """issue #245 主体: WORKING 当前卡必须被 current_card_contract 命中。

    MV-245-A 的靶心 —— 从 IN 子句删掉 'WORKING', 本断言必红。
    这正是 #243 写 WORKING 后完工卡永不收割的回归点: worker 写
    TODO.md completed 后, reaper 必须能经本入口看到这张 WORKING 卡。
    """
    led = _make_ledger(tmp_path)
    _to_status(led, "WORKING")
    row = led.current_card_contract(RUN_ID, TASK_ID)
    assert row is not None, \
        "WORKING 卡必须在结算面上 (issue #245: 否则完工卡永不收割)"
    assert row["task_id"] == TASK_ID
    assert row["team_work_run_id"] == RUN_ID
    assert row["harvest_status"] == "WORKING"


# ---------------------------------------------------------------- A3 终态
@pytest.mark.parametrize("status", TERMINAL)
def test_terminal_statuses_not_settleable(tmp_path, status):
    """终态不被命中: 过滤加 WORKING 不得顺手放进 HARVESTED/CANCELLED/ARCHIVED。"""
    led = _make_ledger(tmp_path)
    _to_status(led, status)
    assert led.current_card_contract(RUN_ID, TASK_ID) is None, \
        f"{status} 是终态, 不该出现在结算 IN 子句里"


# ---------------------------------------------------------------- A4 跨 run
def test_cross_run_working_card_not_matched(tmp_path):
    """非本 run 卡不被命中: 同 task_id 处于 WORKING, 但 run_id 不匹配 ⇒ None。

    正向对照先立 (本 run 命中), 排除「碰巧查不到」造成假绿。
    """
    led = _make_ledger(tmp_path)
    _to_status(led, "WORKING")
    assert led.current_card_contract(RUN_ID, TASK_ID) is not None  # 正向对照
    assert led.current_card_contract(OTHER_RUN_ID, TASK_ID) is None, \
        "跨 run 的 WORKING 卡不得被别的 run 结算"


def test_other_run_card_not_matched(tmp_path):
    """另一张卡登记在别的 run 名下 ⇒ 以本 run 查当前卡不命中 (PENDING 同口径)。

    账本硬约束「一次只有一条 ACTIVE run」+「一 run 一 initiator session」
    (issue #8 护栏): 先建 OTHER run 登记卡, close 掉再换 session 建本 run
    (current_card_contract 只看契约行的 team_work_run_id, 与 run 是否
    ACTIVE 无关)。
    """
    led = Ledger(str(tmp_path / "ledger.db"))
    led.create_team_work_run(OTHER_RUN_ID, "sid_other_245", "需求")
    led.put_contract(TASK_ID, {"required_files": [], "timeout_seconds": 60})
    led.register_team_work_card(OTHER_RUN_ID, TASK_ID)
    led.set_team_work_current_card(OTHER_RUN_ID, TASK_ID)
    led.close_team_work(OTHER_RUN_ID, "issue245 测试收口", final_status="CLOSED")
    led.create_team_work_run(RUN_ID, "sid_main_245", "需求")
    assert led.current_card_contract(RUN_ID, TASK_ID) is None
    assert led.current_card_contract(OTHER_RUN_ID, TASK_ID) is not None


# ---------------------------------------------------------------- A5 空参
def test_empty_args_guard_returns_none(tmp_path):
    """空参守卫 (既有语义顺带钉住): 任一参数为空 ⇒ None。"""
    led = _make_ledger(tmp_path)
    _to_status(led, "WORKING")
    assert led.current_card_contract("", TASK_ID) is None
    assert led.current_card_contract(RUN_ID, "") is None
    assert led.current_card_contract("", "") is None
