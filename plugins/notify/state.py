"""游标持久化 (PLAN §4.3)。

游标 = messages.id 单调锚点; 文件 JSON:
  {"cursor": 12345, "baseline_at": "...Z", "updated_at": "...Z"}
写 = mkstemp 同目录 + os.replace(console.py:546-552 settings 落盘先例)。
首轮无文件 ⇒ 基线 = max(id), 落盘, 本轮不处理任何消息(C1 不回放)。
"""
from __future__ import annotations

import json
import os
import tempfile
import time


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def load_cursor(path: str):
    """返回游标 int; 文件缺失/坏 JSON ⇒ None(触发基线初始化)。"""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.loads(f.read())
        cur = data.get("cursor")
        if isinstance(cur, int) and cur >= 0:
            return cur
    except (OSError, json.JSONDecodeError):
        pass
    return None


def save_cursor(path: str, cursor: int) -> None:
    """原子落盘(mkstemp 同目录 + os.replace)。失败抛 OSError, 由调用方处理。"""
    d = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(d, exist_ok=True)
    payload = {"cursor": int(cursor), "updated_at": _now_iso()}
    existing = {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            existing = json.loads(f.read()) or {}
    except (OSError, json.JSONDecodeError):
        pass
    if "baseline_at" in existing:
        payload["baseline_at"] = existing["baseline_at"]
    fd, tmp = tempfile.mkstemp(dir=d, prefix="notify_state.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False))
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def init_baseline(conn, path: str) -> int:
    """首轮基线 = SELECT MAX(id)(空表=0), 落盘; 本轮不处理任何消息。"""
    row = conn.execute("SELECT MAX(id) FROM messages").fetchone()
    baseline = int(row[0]) if row and row[0] is not None else 0
    d = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(d, exist_ok=True)
    payload = {"cursor": baseline, "baseline_at": _now_iso(), "updated_at": _now_iso()}
    fd, tmp = tempfile.mkstemp(dir=d, prefix="notify_state.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False))
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return baseline
