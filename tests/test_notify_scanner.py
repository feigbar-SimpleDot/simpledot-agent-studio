"""notify-plugin scanner 测试: 临时 sqlite 造 messages 表(全组合)→ 仅口径行
入选(B1/B2/B3/B5); busy 库跳轮(C4)。"""
from __future__ import annotations

import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import notify.scanner as sc  # noqa: E402

DDL = """CREATE TABLE messages (
  id INTEGER PRIMARY KEY, session_id TEXT, role TEXT, content TEXT,
  timestamp REAL, active INTEGER DEFAULT 1, compacted INTEGER DEFAULT 0,
  _compressed_summary INTEGER DEFAULT 0)"""


def make_db(path, rows):
    c = sqlite3.connect(path)
    c.execute(DDL)
    for r in rows:
        c.execute("INSERT INTO messages (id, session_id, role, content, timestamp,"
                  " active, compacted, _compressed_summary)"
                  " VALUES (?,?,?,?,?,?,?,?)", r)
    c.commit()
    c.close()


ALL_ROWS = [
    (1, "s", "assistant", "任务报告样式", 1.0, 1, 0, 0),        # 入选
    (2, "s", "user", "任务报告样式", 1.0, 1, 0, 0),             # B1 收到排除
    (3, "s", "assistant", "澄清样式", 1.0, 1, 0, 0),            # B2 thinking 随 assistant
    (4, "s", "tool", "任务报告样式", 1.0, 1, 0, 0),             # B3 tool_call 排除
    (5, "s", "session_meta", "汇总样式", 1.0, 1, 0, 0),         # B5 元数据
    (6, "s", "assistant", "四类样式", 1.0, 0, 0, 0),            # B5 active=0
    (7, "s", "assistant", "四类样式", 1.0, 1, 1, 0),            # B5 compacted
    (8, "s", "assistant", "四类样式", 1.0, 1, 0, 1),            # B5 压缩摘要
    (9, "s", "assistant", "新发出", 1.0, 1, 0, 0),              # 入选
]


def test_only_outgoing_rows_selected():
    with tempfile.TemporaryDirectory() as d:
        db = str(Path(d) / "state.db")
        make_db(db, ALL_ROWS)
        conn = sc.open_ro(db)
        try:
            got = sc.fetch_new(conn, 0, 100)
            assert [m.id for m in got] == [1, 3, 9]
            assert sc.max_id(conn) == 9
        finally:
            conn.close()


def test_cursor_and_batch_limit():
    with tempfile.TemporaryDirectory() as d:
        db = str(Path(d) / "state.db")
        make_db(db, ALL_ROWS)
        conn = sc.open_ro(db)
        try:
            assert [m.id for m in sc.fetch_new(conn, 1, 100)] == [3, 9]
            assert [m.id for m in sc.fetch_new(conn, 0, 1)] == [1]  # 顺延面
        finally:
            conn.close()


def test_missing_column_fallback(tmp_path=None):
    # 旧库缺 compacted 列 ⇒ OperationalError 降级去条件重试, 不崩
    with tempfile.TemporaryDirectory() as d:
        db = str(Path(d) / "state.db")
        c = sqlite3.connect(db)
        c.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT,"
                  " role TEXT, content TEXT, timestamp REAL)")
        c.execute("INSERT INTO messages VALUES (1,'s','assistant','x',1.0)")
        c.execute("INSERT INTO messages VALUES (2,'s','user','y',1.0)")
        c.commit()
        c.close()
        conn = sc.open_ro(db)
        try:
            assert [m.id for m in sc.fetch_new(conn, 0, 10)] == [1]
        finally:
            conn.close()


def test_locked_db_raises_for_skip():
    # C4: 写事务持锁 ⇒ ro 连接读抛 sqlite3.Error, runner 记日志跳轮
    with tempfile.TemporaryDirectory() as d:
        db = str(Path(d) / "state.db")
        make_db(db, ALL_ROWS[:1])
        writer = sqlite3.connect(db)
        writer.execute("BEGIN EXCLUSIVE")
        writer.execute("INSERT INTO messages VALUES (99,'s','assistant','z',1.0,1,0,0)")
        try:
            conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=0.2)
            try:
                raised = False
                try:
                    conn.execute("SELECT * FROM messages").fetchall()
                except sqlite3.Error:
                    raised = True
                assert raised
            finally:
                conn.close()
        finally:
            writer.rollback()
            writer.close()


def test_partial_missing_column_keeps_other_conditions(tmp_path=None):
    # S-2: 仅缺 _compressed_summary 的旧库 ⇒ 只剔除该列条件,
    # active=0 / compacted 行仍被排除(红线 2 边界), 不整体回退
    with tempfile.TemporaryDirectory() as d:
        db = str(Path(d) / "state.db")
        c = sqlite3.connect(db)
        c.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT,"
                  " role TEXT, content TEXT, timestamp REAL, active INTEGER,"
                  " compacted INTEGER)")
        c.execute("INSERT INTO messages VALUES (1,'s','assistant','入选',1.0,1,0)")
        c.execute("INSERT INTO messages VALUES (2,'s','assistant','active0',1.0,0,0)")
        c.execute("INSERT INTO messages VALUES (3,'s','assistant','压缩',1.0,1,1)")
        c.commit()
        c.close()
        conn = sc.open_ro(db)
        try:
            assert [m.id for m in sc.fetch_new(conn, 0, 10)] == [1]
        finally:
            conn.close()


def test_missing_column_logs_warning(tmp_path=None):
    # S-2: 缺列降级必须记 warning(可审计)
    import logging
    lg = logging.getLogger("scanner-warn-test")
    lg.handlers.clear()
    lg.propagate = False
    recs = []
    class Cap(logging.Handler):
        def emit(self, record):
            recs.append(record.getMessage())
    lg.addHandler(Cap())
    with tempfile.TemporaryDirectory() as d:
        db = str(Path(d) / "state.db")
        c = sqlite3.connect(db)
        c.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT,"
                  " role TEXT, content TEXT, timestamp REAL)")
        c.execute("INSERT INTO messages VALUES (1,'s','assistant','x',1.0)")
        c.commit()
        c.close()
        conn = sc.open_ro(db)
        try:
            sc.fetch_new(conn, 0, 10, log=lg)
        finally:
            conn.close()
    assert any("缺列" in r for r in recs)
