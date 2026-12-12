# test_team_work_actives.py - C7 UI multi-active display tests
import pytest
import json
from pathlib import Path
from unittest.mock import Mock, patch, MagicMock
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))

try:
    from mw.console import api_tasks, _api_tasks_active, _build_team_work_actives
    from mw.ledger import Ledger
except ImportError as e:
    pytest.skip(f"Cannot import console modules: {e}", allow_module_level=True)


class TestTeamWorkActivesList:
    """Test the new team_work_actives list key (C7 requirement 1)."""
    
    @patch('mw.console.Ledger')
    @patch('mw.console._ro_query')
    def test_actives_list_key_exists(self, mock_ro_query, MockLedger):
        """Verify team_work_actives is a list with correct structure."""
        # Setup mock ledger
        mock_ledger_instance = Mock()
        MockLedger.return_value = mock_ledger_instance
        
        # Two active runs for N=2 scenario
        run1 = {
            'run_id': 'run_aaa111',
            'initiator_session': 'session_a',
            'initial_task': 'Task A',
            'project_workspace': 'ws_alpha',
            'current_card_id': 'card_a',
            'card_count': 3,
            'created_at': '2026-12-10T01:00:00Z',
            'status': 'ACTIVE',
        }
        run2 = {
            'run_id': 'run_bbb222',
            'initiator_session': 'session_b',
            'initial_task': 'Task B',
            'project_workspace': 'ws_beta',
            'current_card_id': 'card_b',
            'card_count': 5,
            'created_at': '2026-12-10T01:05:00Z',
            'status': 'ACTIVE',
        }
        
        mock_ledger_instance.get_active_team_runs.return_value = [run1, run2]
        mock_ledger_instance.count_active_runs.return_value = 2
        mock_ledger_instance.get_active_team_work.return_value = run1
        
        # Mock derive_run_overview
        mock_ledger_instance.derive_run_overview.side_effect = lambda rid: {
            'state': 'ACTIVE' if rid == 'run_aaa111' else 'HANDOFF',
            'holder_state': 'WORKING' if rid == 'run_aaa111' else None,
            'has_active_run': True,
        }
        
        # Mock _ro_query to return empty lists for all queries
        mock_ro_query.return_value = []
        
        result = api_tasks()
        
        assert 'team_work_actives' in result, "Missing team_work_actives key"
        assert isinstance(result['team_work_actives'], list), "team_work_actives must be a list"
        assert len(result['team_work_actives']) == 2, "N=2 scenario should have 2 actives"
    
    @patch('mw.console.Ledger')
    @patch('mw.console._ro_query')
    def test_old_single_key_preserved(self, mock_ro_query, MockLedger):
        """Verify old team_work_active single key still works (backward compat)."""
        mock_ledger_instance = Mock()
        MockLedger.return_value = mock_ledger_instance
        
        run1 = {
            'run_id': 'run_aaa111',
            'initiator_session': 'session_a',
            'initial_task': 'Task A',
            'project_workspace': 'ws_alpha',
            'current_card_id': 'card_a',
            'card_count': 3,
            'created_at': '2026-12-10T01:00:00Z',
            'status': 'ACTIVE',
        }
        
        mock_ledger_instance.get_active_team_runs.return_value = [run1]
        mock_ledger_instance.count_active_runs.return_value = 1
        mock_ledger_instance.get_active_team_work.return_value = run1
        mock_ledger_instance.derive_run_overview.return_value = {'state': 'ACTIVE', 'holder_state': 'WORKING'}
        mock_ro_query.return_value = []
        
        result = api_tasks()
        
        # Old key must still exist
        assert 'team_work_active' in result, "Backward compat: team_work_active missing"
        
        # It should be the first element or None
        if result['team_work_actives']:
            assert result['team_work_active'] == result['team_work_actives'][0], (
                "team_work_active should equal first active"
            )
        else:
            assert result['team_work_active'] is None, "No actives => team_work_active should be None"
    
    @patch('mw.console.Ledger')
    @patch('mw.console._ro_query')
    def test_active_count_matches_list_length(self, mock_ro_query, MockLedger):
        """Verify team_work_active_count reflects actual count."""
        mock_ledger_instance = Mock()
        MockLedger.return_value = mock_ledger_instance
        
        runs = [
            {
                'run_id': f'run_{i}',
                'initiator_session': f'session_{i}',
                'initial_task': f'Task {i}',
                'project_workspace': f'ws_{i}',
                'current_card_id': f'card_{i}',
                'card_count': i + 1,
                'created_at': f'2026-12-10T01:0{i}:00Z',
                'status': 'ACTIVE',
            }
            for i in range(3)
        ]
        
        mock_ledger_instance.get_active_team_runs.return_value = runs
        mock_ledger_instance.count_active_runs.return_value = 3
        mock_ledger_instance.get_active_team_work.return_value = runs[0]
        mock_ledger_instance.derive_run_overview.return_value = {'state': 'ACTIVE', 'holder_state': 'WORKING'}
        mock_ro_query.return_value = []
        
        result = api_tasks()
        
        expected_count = len(result['team_work_actives'])
        assert result['team_work_active_count'] == expected_count, (
            f"Count mismatch: expected {expected_count}, got {result['team_work_active_count']}"
        )
    
    @patch('mw.console.Ledger')
    @patch('mw.console._ro_query')
    def test_active_structure_complete(self, mock_ro_query, MockLedger):
        """Each active element should have required fields."""
        mock_ledger_instance = Mock()
        MockLedger.return_value = mock_ledger_instance
        
        run1 = {
            'run_id': 'run_aaa111',
            'initiator_session': 'session_a',
            'initial_task': 'Task A',
            'project_workspace': 'ws_alpha',
            'current_card_id': 'card_a',
            'card_count': 3,
            'created_at': '2026-12-10T01:00:00Z',
            'status': 'ACTIVE',
        }
        
        mock_ledger_instance.get_active_team_runs.return_value = [run1]
        mock_ledger_instance.count_active_runs.return_value = 1
        mock_ledger_instance.get_active_team_work.return_value = run1
        mock_ledger_instance.derive_run_overview.return_value = {'state': 'ACTIVE', 'holder_state': 'WORKING'}
        mock_ro_query.return_value = []
        
        result = api_tasks()
        
        required_fields = [
            'run_id', 'initiator_session', 'initial_task',
            'project_workspace', 'current_card_id', 'card_count',
            'created_at', 'status', 'state', 'holder_state',
        ]
        
        for active in result['team_work_actives']:
            for field in required_fields:
                assert field in active, f"Missing field '{field}' in active {active.get('run_id')}"


class TestBackwardCompatibility:
    """Ensure old single-run consumers don't break."""
    
    @patch('mw.console.Ledger')
    @patch('mw.console._ro_query')
    def test_lightweight_endpoint_compat(self, mock_ro_query, MockLedger):
        """_api_tasks_active should also support multi-run."""
        mock_ledger_instance = Mock()
        MockLedger.return_value = mock_ledger_instance
        
        run1 = {
            'run_id': 'run_aaa111',
            'initiator_session': 'session_a',
            'initial_task': 'Task A',
            'project_workspace': 'ws_alpha',
            'current_card_id': 'card_a',
            'card_count': 3,
            'created_at': '2026-12-10T01:00:00Z',
            'status': 'ACTIVE',
        }
        
        mock_ledger_instance.get_active_team_runs.return_value = [run1]
        mock_ledger_instance.count_active_runs.return_value = 1
        mock_ledger_instance.get_active_team_work.return_value = run1
        mock_ledger_instance.derive_run_overview.return_value = {'state': 'ACTIVE', 'holder_state': 'WORKING'}
        mock_ro_query.return_value = []
        
        result = _api_tasks_active()
        
        # Must have both keys
        assert 'team_work_active' in result
        assert 'team_work_actives' in result
        
        # Count should match
        if result['team_work_actives']:
            assert result['team_work_active'] == result['team_work_actives'][0]


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
