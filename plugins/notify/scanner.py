"""只读扫描 (PLAN §4 / BRIEF-V2 §2.1)。

「发出」口径 SQL(红线 2, BRIEF-V2 §2.1): role='assistant' 且 active=1 且非压缩行;
user/tool/session_meta/thinking 天然被 role 条件排除。
连接一律 mode=ro 短连接; sqlite3.Error ⇒ 调用方跳轮不计失败(C4)。
"""
from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass

BATCH_LIMIT = 20

# 「发出」口径逐列条件(红线 2): 列名 → WHERE 片段。旧库缺某列时仅剔除该列
# 条件并记 warning(PLAN §4.2 向前兼容, 逐列降级粒度)。
_OPTIONAL_CONDS = (("active = 1", "active"),
                   ("COALESCE(compacted, 0) = 0", "compacted"),
                   ("COALESCE(_compressed_summary, 0) = 0", "_compressed_summary"))


def _columns(conn: sqlite3.Connection) -> set:
    try:
        return {r[1] for r in conn.execute("PRAGMA table_info(messages)")}
    except sqlite3.Error:
        return set()


def _build_sql(cols: set) -> str:
    conds = ["id > ?", "role = 'assistant'"]
    conds += [c for c, name in _OPTIONAL_CONDS if name in cols]
    return ("SELECT id, session_id, role, content, timestamp FROM messages "
            "WHERE " + " AND ".join(conds) + " ORDER BY id ASC LIMIT ?")


@dataclass
class Message:
    id: int
    session_id: str
    content: str
    timestamp: object = None


def open_ro(db: str) -> sqlite3.Connection:
    """只读短连接(PLAN §4.1; console._ro_query 先例)。"""
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def max_id(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT MAX(id) FROM messages").fetchone()
    return int(row[0]) if row and row[0] is not None else 0


def fetch_new(conn: sqlite3.Connection, cursor: int,
              limit: int = BATCH_LIMIT, log=None) -> list[Message]:
    """取 id>cursor 的「发出」消息, id 升序, 至多 limit 条。

    sqlite3.Error(含 locked)原样抛出, 由 runner 记日志跳轮(C4)。
    旧库列缺失 ⇒ 逐列探测: 仅剔除缺失列的条件并记 warning(向前兼容,
    保留其余列条件, 不整体回退); 必需列(session_id/content 等)缺失仍抛错。
    """
    cols = _columns(conn)
    missing = [name for _, name in _OPTIONAL_CONDS if cols and name not in cols]
    if missing and log is not None:
        log.warning("[scanner] 旧库缺列 %s, 剔除对应条件降级(红线 2 边界)",
                    ",".join(missing))
    try:
        rows = conn.execute(_build_sql(cols), (cursor, limit)).fetchall()
    except sqlite3.OperationalError as e:
        msg = str(e)
        if "no such column" in msg:
            # PRAGMA 探测未覆盖的兜底: 逐列剔除重试
            dropped = set()
            for cond, name in _OPTIONAL_CONDS:
                try:
                    rows = conn.execute(_build_sql(cols - dropped),
                                        (cursor, limit)).fetchall()
                    break
                except sqlite3.OperationalError as e2:
                    if "no such column" not in str(e2):
                        raise
                    dropped.add(name)
            else:
                raise e
            if log is not None and dropped:
                log.warning("[scanner] 旧库缺列 %s, 剔除对应条件降级(红线 2 边界)",
                            ",".join(sorted(dropped)))
        else:
            raise
    out: list[Message] = []
    for r in rows:
        out.append(Message(id=int(r["id"]), session_id=r["session_id"],
                           content=r["content"] or "", timestamp=r["timestamp"]))
    return out
