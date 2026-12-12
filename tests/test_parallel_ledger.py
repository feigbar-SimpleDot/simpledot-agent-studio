"""Test parallel ledger data layer (issue#272 C1)."""
import os
import sqlite3
import tempfile
import pytest
from mw.ledger import (
    Ledger, 
    ParallelLimitError, 
    WorkspaceBusyError,
    SessionAlreadyBoundError
)


def test_old_db_migration_preserves_data(tmp_path):
    """Test that migrating old DB preserves all data."""
    db_path = tmp_path / "ledger_old.db"
    
    # Create old schema DB (without expression index)
    conn = sqlite3.connect(str(db_path))
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS team_work_runs (
            run_id              TEXT PRIMARY KEY,
            initiator_session   TEXT NOT NULL,
            initial_task        TEXT NOT NULL,
            project_workspace   TEXT,
            current_card_id     TEXT,
            status              TEXT NOT NULL DEFAULT 'ACTIVE'
                CHECK(status IN ('ACTIVE','HOLD','CLOSED','ABORTED','ARCHIVED')),
            card_count          INTEGER NOT NULL DEFAULT 0,
            created_at          REAL NOT NULL,
            closed_at           REAL,
            closed_reason       TEXT,
            last_null_slot_knock_at REAL,
            current_card_cleared_at REAL,
            current_card_handoff_at REAL,
            last_waiting_at     REAL,
            hold_reason         TEXT,
            hold_actor          TEXT,
            hold_at             REAL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_team_work_one_active
            ON team_work_runs(status) WHERE status='ACTIVE';
    """)
    
    # Insert test data
    conn.execute("""
        INSERT INTO team_work_runs 
        (run_id, initiator_session, initial_task, project_workspace, status, created_at)
        VALUES ('run1', 'sess1', 'task1', '/workspace1', 'ACTIVE', 1000.0)
    """)
    conn.execute("""
        INSERT INTO team_work_runs 
        (run_id, initiator_session, initial_task, project_workspace, status, created_at)
        VALUES ('run2', 'sess2', 'task2', '/workspace2', 'HOLD', 1001.0)
    """)
    conn.commit()
    conn.close()
    
    # Migrate by opening Ledger
    ledger = Ledger(str(db_path))
    
    # Verify data preserved
    runs = ledger.get_active_team_runs()
    assert len(runs) == 1
    assert runs[0]['run_id'] == 'run1'
    assert runs[0]['project_workspace'] == '/workspace1'
    
    # Verify count
    assert ledger.count_active_runs() == 1
    
    ledger.close()


def test_same_workspace_active_rejected(tmp_path, monkeypatch):
    """Test that two ACTIVE runs in same workspace are rejected at DB level."""
    # Set max_parallel_runs to allow multiple runs
    monkeypatch.setenv("MW_MAX_PARALLEL_RUNS", "10")
    
    db_path = tmp_path / "ledger.db"
    ledger = Ledger(str(db_path))
    
    # First run should succeed
    ledger.create_team_work_run('run1', 'sess1', 'task1', '/workspace1')
    
    # Second run in SAME workspace should fail with WorkspaceBusyError
    with pytest.raises(WorkspaceBusyError):
        ledger.create_team_work_run('run2', 'sess2', 'task2', '/workspace1')
    
    # Different workspace should succeed
    ledger.create_team_work_run('run2', 'sess2', 'task2', '/workspace2')
    
    runs = ledger.get_active_team_runs()
    assert len(runs) == 2
    
    ledger.close()


def test_null_workspace_empty_bucket_single_occupancy(tmp_path, monkeypatch):
    """Test that NULL workspace (empty bucket) allows only one ACTIVE run."""
    # Set max_parallel_runs to allow multiple runs
    monkeypatch.setenv("MW_MAX_PARALLEL_RUNS", "10")
    
    db_path = tmp_path / "ledger.db"
    ledger = Ledger(str(db_path))
    
    # First NULL workspace run should succeed
    ledger.create_team_work_run('run1', 'sess1', 'task1', None)
    
    # Second NULL workspace run should fail (empty bucket occupied)
    with pytest.raises(WorkspaceBusyError):
        ledger.create_team_work_run('run2', 'sess2', 'task2', None)
    
    # Non-NULL workspace should still work
    ledger.create_team_work_run('run3', 'sess3', 'task3', '/workspace3')
    
    ledger.close()


def test_count_and_list_consistency(tmp_path, monkeypatch):
    """Test that count_active_runs() matches len(get_active_team_runs())."""
    # Set max_parallel_runs to allow multiple runs
    monkeypatch.setenv("MW_MAX_PARALLEL_RUNS", "10")
    
    db_path = tmp_path / "ledger.db"
    ledger = Ledger(str(db_path))
    
    # Initially empty
    assert ledger.count_active_runs() == 0
    assert len(ledger.get_active_team_runs()) == 0
    
    # Add runs across different workspaces
    ledger.create_team_work_run('run1', 'sess1', 'task1', '/ws1')
    ledger.create_team_work_run('run2', 'sess2', 'task2', '/ws2')
    
    assert ledger.count_active_runs() == 2
    runs = ledger.get_active_team_runs()
    assert len(runs) == 2
    assert ledger.count_active_runs() == len(runs)
    
    ledger.close()


def test_parallel_limit_exception(tmp_path):
    """Test ParallelLimitError when max_parallel_runs exceeded."""
    db_path = tmp_path / "ledger.db"
    ledger = Ledger(str(db_path))
    
    # Set max_parallel_runs to 1 (default)
    # First run should succeed
    ledger.create_team_work_run('run1', 'sess1', 'task1', '/ws1')
    
    # Second run should fail with ParallelLimitError (global limit)
    with pytest.raises(ParallelLimitError):
        ledger.create_team_work_run('run2', 'sess2', 'task2', '/ws2')
    
    ledger.close()


def test_workspace_busy_exception(tmp_path, monkeypatch):
    """Test WorkspaceBusyError can be isinstance-checked."""
    # Set max_parallel_runs to allow multiple runs
    monkeypatch.setenv("MW_MAX_PARALLEL_RUNS", "10")
    
    db_path = tmp_path / "ledger.db"
    ledger = Ledger(str(db_path))
    
    ledger.create_team_work_run('run1', 'sess1', 'task1', '/ws1')
    
    try:
        ledger.create_team_work_run('run2', 'sess2', 'task2', '/ws1')
        assert False, "Should have raised WorkspaceBusyError"
    except Exception as e:
        assert isinstance(e, WorkspaceBusyError)
        assert isinstance(e, sqlite3.IntegrityError)
    
    ledger.close()


def test_deprecated_get_active_team_work_still_works(tmp_path):
    """Test that deprecated get_active_team_work() still functions."""
    db_path = tmp_path / "ledger.db"
    ledger = Ledger(str(db_path))
    
    ledger.create_team_work_run('run1', 'sess1', 'task1', '/ws1')
    
    # Old API still works (returns first ACTIVE run)
    result = ledger.get_active_team_work()
    assert result is not None
    assert result['run_id'] == 'run1'
    
    ledger.close()


def test_cross_workspace_multiple_runs(tmp_path, monkeypatch):
    """Test that multiple workspaces can have concurrent ACTIVE runs."""
    # Set max_parallel_runs to allow multiple runs
    monkeypatch.setenv("MW_MAX_PARALLEL_RUNS", "10")
    
    db_path = tmp_path / "ledger.db"
    ledger = Ledger(str(db_path))
    
    # Create runs in different workspaces
    ledger.create_team_work_run('run1', 'sess1', 'task1', '/ws1')
    ledger.create_team_work_run('run2', 'sess2', 'task2', '/ws2')
    ledger.create_team_work_run('run3', 'sess3', 'task3', '/ws3')
    
    runs = ledger.get_active_team_runs()
    assert len(runs) == 3
    assert ledger.count_active_runs() == 3
    
    ledger.close()
