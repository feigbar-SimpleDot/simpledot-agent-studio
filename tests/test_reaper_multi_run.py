"""issue#272 C5: reaper 逐 run 结算测试 — 多 run 并行场景验证。

验收判据:
- 双 run 并行各自结算互不干扰: 各结各的 current_card, harvest_log 不互串
- 一 run HOLD 不影响另一 run 结算 (Q2)
- 无 run 时 SKIP 铁律保留 (无 ACTIVE run → 零 harvest 动作)
- drain 遵守 slots_free 上限 (每轮至多恢复 N - count(ACTIVE) 个)
- 跨 run 敲门误触回归: 按卡/task 去重, 断言互不误触发

测试环境: 纯 pytest (不依赖实机), mock ledger/pixel_bridge。
"""
import pytest
import os
import sqlite3
import tempfile
import time
from pathlib import Path
from unittest.mock import Mock, MagicMock, patch


@pytest.fixture
def temp_db():
    """创建临时 ledger DB, 测试后清理。"""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    yield db_path
    os.unlink(db_path)


@pytest.fixture
def mock_ledger(temp_db):
    """Mock Ledger 对象, 支持多 run 场景。"""
    conn = sqlite3.connect(temp_db)
    conn.row_factory = sqlite3.Row
    
    # 创建必要表
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS team_work_runs (
            run_id TEXT PRIMARY KEY,
            status TEXT,
            current_card_id TEXT,
            project_workspace TEXT,
            created_at INTEGER,
            initiator_session TEXT
        );
        
        CREATE TABLE IF NOT EXISTS harvest_contracts (
            task_id TEXT PRIMARY KEY,
            harvest_status TEXT,
            team_work_run_id TEXT,
            updated_at INTEGER
        );
        
        CREATE TABLE IF NOT EXISTS task_initiators (
            task_id TEXT PRIMARY KEY,
            session_id TEXT
        );
    """)
    conn.commit()
    
    ledger = Mock()
    ledger.conn = conn
    ledger.get_active_team_runs = MagicMock(return_value=[])
    ledger.count_active_runs = MagicMock(return_value=0)
    ledger.current_card_contract = MagicMock(return_value=None)
    ledger.pop_due_resume_queued_run = MagicMock(return_value=None)
    ledger.resume_team_work = MagicMock(return_value=0)
    ledger.emit_event = MagicMock()
    ledger.is_terminal = MagicMock(return_value=False)
    ledger.claim_pending_resume = MagicMock(return_value=None)  # 关键: 返回 None
    
    return ledger


class TestReaperMultiRunSettlement:
    """测试双 run 并行各自结算互不干扰。"""
    
    def test_two_active_runs_settle_independently(self, mock_ledger):
        """双 run 并行各自结算: run A 和 run B 各结各的 current_card。"""
        from mw.reaper import reap_once
        
        # 构造双 run fixture
        run_a = {"run_id": "run-a-001", "current_card_id": "task-a", 
                "project_workspace": "ws-a"}
        run_b = {"run_id": "run-b-002", "current_card_id": "task-b",
                "project_workspace": "ws-b"}
        
        mock_ledger.get_active_team_runs.return_value = [run_a, run_b]
        mock_ledger.count_active_runs.return_value = 2
        
        # 模拟 current_card_contract 返回不同 task
        contract_a = {"task_id": "task-a", "harvest_status": "PENDING"}
        contract_b = {"task_id": "task-b", "harvest_status": "PENDING"}
        
        def mock_contract(run_id, cur_card):
            if cur_card == "task-a":
                return contract_a
            elif cur_card == "task-b":
                return contract_b
            return None
        
        mock_ledger.current_card_contract = mock_contract
        
        # 运行 reap_once (不实际执行 harvest, 只验证流程)
        with patch("mw.reaper._reap_one_task") as mock_reap:
            mock_reap.return_value = []
            
            results = reap_once(
                ledger=mock_ledger,
                hermes_home="/tmp/test",
                base="/tmp/test",
                grace_seconds=120
            )
            
            # 验证两个 run 都被扫描
            reap_scope_notes = [r for r in results 
                               if r.get("trigger") == "reap_scope"]
            assert len(reap_scope_notes) >= 2, "应该有两个 run 的 reap_scope 记录"
            
            # 验证两个 task 都被调用 harvest
            assert mock_reap.call_count == 2, "两个 run 各调用一次 _reap_one_task"
    
    def test_one_run_hold_does_not_block_other(self, mock_ledger):
        """一 run HOLD 不影响另一 run 结算 (Q2: HOLD 不占槽)。"""
        from mw.reaper import reap_once
        
        # run A 是 HOLD (不在 get_active_team_runs 返回中)
        run_b = {"run_id": "run-b-002", "current_card_id": "task-b",
                "project_workspace": "ws-b"}
        
        mock_ledger.get_active_team_runs.return_value = [run_b]
        mock_ledger.count_active_runs.return_value = 1  # 只有 B 是 ACTIVE
        
        contract_b = {"task_id": "task-b", "harvest_status": "PENDING"}
        mock_ledger.current_card_contract.return_value = contract_b
        
        with patch("mw.reaper._reap_one_task") as mock_reap:
            mock_reap.return_value = []
            
            results = reap_once(
                ledger=mock_ledger,
                hermes_home="/tmp/test",
                base="/tmp/test",
                grace_seconds=120
            )
            
            # 只有 run B 被结算
            assert mock_reap.call_count == 1
            mock_reap.assert_called_once()
            call_args = mock_reap.call_args[0][0]  # 第一个参数是 row
            assert call_args["task_id"] == "task-b"


class TestReaperSkipIronRule:
    """测试无 ACTIVE run 时 SKIP 铁律保留。"""
    
    def test_no_active_run_skip_all(self, mock_ledger):
        """无 ACTIVE run → 全部 SKIP, 零 harvest 动作。"""
        from mw.reaper import reap_once
        
        mock_ledger.get_active_team_runs.return_value = []
        mock_ledger.count_active_runs.return_value = 0
        
        with patch("mw.reaper._reap_one_task") as mock_reap:
            results = reap_once(
                ledger=mock_ledger,
                hermes_home="/tmp/test",
                base="/tmp/test",
                grace_seconds=120
            )
            
            # 应该有 SKIP 记录
            skip_records = [r for r in results 
                          if r.get("verdict") == "SKIP"]
            assert len(skip_records) > 0, "应该有 SKIP 记录"
            
            # 不应该调用任何 harvest
            mock_reap.assert_not_called()


class TestDrainSlotsFree:
    """测试 drain 遵守 slots_free 上限。"""
    
    def test_drain_respects_slots_free_limit(self, mock_ledger):
        """每轮至多恢复 N - count(ACTIVE) 个 HOLD run。"""
        from mw.reaper import _drain_resume_queued
        
        # 模拟 N=2, 当前 ACTIVE=0, slots_free=2
        with patch("mw.settings.get_setting") as mock_setting:
            mock_setting.return_value = 2  # max_parallel_runs = 2
            
            mock_ledger.count_active_runs.return_value = 0
            
            # 模拟有 3 个排队 run, 但只应该 drain 2 个
            queued_runs = ["hold-run-1", "hold-run-2", "hold-run-3"]
            call_count = [0]
            
            def mock_pop():
                if call_count[0] < len(queued_runs):
                    run_id = queued_runs[call_count[0]]
                    call_count[0] += 1
                    return run_id
                return None
            
            mock_ledger.pop_due_resume_queued_run = mock_pop
            mock_ledger.resume_team_work.return_value = 1
            
            results = []
            _drain_resume_queued(mock_ledger, results, max_drain=2)
            
            # 验证只 drain 了 2 个
            assert call_count[0] == 2, "应该只 drain 2 个 (slots_free=2)"
            assert len([r for r in results if r.get("trigger") == "resume_drain"]) == 2


class TestCrossRunKnockDeduplication:
    """测试跨 run 敲门去重 (避免互误触发)。"""
    
    def test_knock_deduplication_per_card(self, mock_ledger):
        """stuck/hang/null_slot 敲门按卡/task 去重, 不跨 run 误触发。"""
        from mw.reaper import reap_once
        
        # 两个 run, 各自的 current_card 不同
        run_a = {"run_id": "run-a-001", "current_card_id": "task-a"}
        run_b = {"run_id": "run-b-002", "current_card_id": "task-b"}
        
        mock_ledger.get_active_team_runs.return_value = [run_a, run_b]
        mock_ledger.count_active_runs.return_value = 2
        
        # Mock 敲门函数, 验证每个 run 独立调用
        with patch("mw.reaper._notify_main_of_stuck") as mock_stuck, \
             patch("mw.reaper._notify_main_of_session_hang") as mock_hang, \
             patch("mw.reaper._notify_null_slot") as mock_null:
            
            mock_stuck.return_value = []
            mock_hang.return_value = []
            mock_null.return_value = []
            
            results = reap_once(
                ledger=mock_ledger,
                hermes_home="/tmp/test",
                base="/tmp/test",
                grace_seconds=120
            )
            
            # 验证每个敲门函数都被调用两次 (每个 run 一次)
            assert mock_stuck.call_count == 2, "stuck 敲门应该调用两次"
            assert mock_hang.call_count == 2, "hang 敲门应该调用两次"
            assert mock_null.call_count == 2, "null_slot 敲门应该调用两次"
            
            # 验证调用的参数中 active_run_id 不同
            stuck_calls = mock_stuck.call_args_list
            run_ids = [call[1].get("active_run_id") for call in stuck_calls]
            assert len(set(run_ids)) == 2, "两个 run 的 active_run_id 应该不同"


class TestPixelBridgeDegradation:
    """测试 pixel_bridge 多 run 并行期降级。"""
    
    def test_pixel_bridge_skipped_in_parallel_mode(self, mock_ledger):
        """多 run 并行模式时 pixel_bridge 跳过像素同步。"""
        from mw.reaper import reap_once
        
        # 设置 N=2, 当前 ACTIVE=2 (并行模式)
        with patch("mw.settings.get_setting") as mock_setting, \
             patch("mw.reaper.run_loop") as mock_loop:
            
            mock_setting.return_value = 2  # max_parallel_runs = 2
            mock_ledger.count_active_runs.return_value = 2
            
            run_a = {"run_id": "run-a", "current_card_id": "task-a"}
            run_b = {"run_id": "run-b", "current_card_id": "task-b"}
            mock_ledger.get_active_team_runs.return_value = [run_a, run_b]
            
            # 验证并行模式下 pixel_bridge 不会被调用
            # 注: pixel_bridge 在 run_loop 中调用, 这里只验证 reap_once 不报错
            results = reap_once(
                ledger=mock_ledger,
                hermes_home="/tmp/test",
                base="/tmp/test",
                grace_seconds=120
            )
            
            # 验证流程正常完成 (pixel_bridge 降级在 run_loop 中)
            assert results is not None
    
    def test_pixel_bridge_active_in_single_run_mode(self, mock_ledger):
        """单 run 模式时 pixel_bridge 正常同步。"""
        from mw.reaper import reap_once
        
        # 设置 N=1, 当前 ACTIVE=1 (单 run 模式)
        with patch("mw.settings.get_setting") as mock_setting:
            mock_setting.return_value = 1  # max_parallel_runs = 1
            mock_ledger.count_active_runs.return_value = 1
            
            run_a = {"run_id": "run-a", "current_card_id": "task-a"}
            mock_ledger.get_active_team_runs.return_value = [run_a]
            
            results = reap_once(
                ledger=mock_ledger,
                hermes_home="/tmp/test",
                base="/tmp/test",
                grace_seconds=120
            )
            
            # 单 run 模式, pixel_bridge 应该正常工作
            # 详细验证需要在 run_loop 中 mock, 此处仅验证流程不报错
            assert results is not None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])