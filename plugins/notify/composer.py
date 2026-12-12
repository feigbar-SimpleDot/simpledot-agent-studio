"""上下文搜集 + 富文本整理 (PLAN §6)。

不用 agentic 工具循环: 代码有界搜集(≤6 文件/单文件 4KB/总 16KB, realpath
必须以 /share_workspace/ 为前缀防 `..` 穿透), 单次 LLM 调用(60s 超时),
失败 ⇒ minimal_notification 降级(E5, 游标照常推进, 无静默丢失)。
LLM 全程不触文件系统(红线 5 的「只读 workspace」由代码搜集保证)。
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import urllib.request
from pathlib import Path

from .channels import CATEGORY_LABELS
from .prompts import COMPOSE_MESSAGE_MAX_CHARS, COMPOSE_TEMPLATES

COMPOSE_TIMEOUT_S = 60
MAX_FILES = 6
PER_FILE_BYTES = 4096
TOTAL_BYTES = 16384
ALLOWED_PREFIX = "/share_workspace/"

_TASK_RE = re.compile(r"t_[0-9a-f]{7,8}")
_PATH_RE = re.compile(r"/share_workspace/\S+")


class ComposeError(Exception):
    pass


def extract_refs(content: str):
    """从消息原文提取 (task_id|None, [显式绝对路径]) (PLAN §6.1 第 1 步)。"""
    text = content or ""
    tasks = _TASK_RE.findall(text)
    paths = [p.rstrip(".,;:)]」】\"'") for p in _PATH_RE.findall(text)]
    return (tasks[0] if tasks else None), paths


def workspace_for_task(task_id: str | None) -> str | None:
    """ledger.db task_sessions.workspace 只读解析(查不到 ⇒ None, 跳过)。"""
    if not task_id:
        return None
    from .config import ledger_db_path
    db = ledger_db_path()
    if not os.path.exists(db):
        return None
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
        try:
            row = conn.execute(
                "SELECT workspace FROM task_sessions WHERE task_id = ?",
                (task_id,)).fetchone()
            return str(row[0]) if row and row[0] else None
        finally:
            conn.close()
    except sqlite3.Error:
        return None


def _safe_read(path: str) -> str | None:
    """realpath 后必须以 ALLOWED_PREFIX 开头(防 `..` 穿透); 读失败静默跳过。"""
    try:
        rp = os.path.realpath(path)
    except OSError:
        return None
    if not rp.startswith(ALLOWED_PREFIX):
        return None
    try:
        p = Path(rp)
        if not p.is_file():
            return None
        return p.read_text(encoding="utf-8", errors="replace")[:PER_FILE_BYTES]
    except OSError:
        return None


def gather_context(message: str, category: str,
                   workspace: str | None = None) -> list[tuple[str, str]]:
    """有界搜集候选文件 → [(路径, 摘录)] (PLAN §6.1)。

    workspace 可由调用方传入(runner 已解析过, 避免重复 ledger 只读查询);
    未传时按消息内 task_id 自行解析。
    """
    task_id, explicit_paths = extract_refs(message)
    if workspace is None:
        workspace = workspace_for_task(task_id)
    candidates: list[str] = []

    def add(p):
        if p and p not in candidates:
            candidates.append(p)

    # 分类差异化必收(§6.1 第 5 步)
    for p in explicit_paths:
        add(p)
    if workspace:
        add(os.path.join(workspace, "TODO.md"))
        if category == "clarification":
            add(os.path.join(workspace, ".clarify.json"))
            if task_id:
                add(os.path.join(workspace, ".tasks", task_id, ".clarify.json"))
        # 消息中提到的产物文件名: workspace 一层 glob
        for name in re.findall(r"[\w.\-]+\.(?:md|json|log|txt|py|csv)", message or ""):
            try:
                for hit in sorted(Path(workspace).glob(name))[:2]:
                    add(str(hit))
            except OSError:
                pass
    elif category == "clarification":
        # 无 workspace 时仍尝试消息里的 .clarify.json 相对线索
        pass

    out: list[tuple[str, str]] = []
    total = 0
    for c in candidates:
        if len(out) >= MAX_FILES or total >= TOTAL_BYTES:
            break
        text = _safe_read(c)
        if text is None:
            continue
        budget = min(PER_FILE_BYTES, TOTAL_BYTES - total)
        excerpt = text[:budget]
        total += len(excerpt.encode("utf-8", "replace"))
        out.append((os.path.realpath(c), excerpt))
    return out


def _post_chat(base_url: str, api_key: str, model: str, prompt: str,
               timeout: float) -> str:
    """单次 chat/completions 调用; 任何失败抛 ComposeError。"""
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
    }
    import json as _json
    data = _json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(f"{base_url}/chat/completions",
                                 data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    if api_key:
        req.add_header("Authorization", f"Bearer {api_key}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                raise ComposeError(f"compose http {resp.status}")
            payload = _json.loads(resp.read().decode("utf-8", "replace"))
        return payload["choices"][0]["message"]["content"]
    except ComposeError:
        raise
    except Exception as e:
        raise ComposeError(f"{type(e).__name__}: {e}") from e


def compose_markdown(message: str, verdict, ctx: list[tuple[str, str]],
                     cfg, ep) -> str:
    """单次 LLM 整理(60s); 失败抛 ComposeError, 由 runner 降级。"""
    base_url, api_key, default_model = ep
    model = (getattr(cfg, "llm_model", "") or "").strip() or default_model
    if not model:
        raise ComposeError("no compose model configured")
    template = COMPOSE_TEMPLATES.get(verdict.category)
    if template is None:
        raise ComposeError(f"no template for {verdict.category!r}")
    task_id, _ = extract_refs(message)
    ctx_text = "\n\n".join(f"--- {p} ---\n{t}" for p, t in ctx) or "(无)"
    prompt = template.format(
        category_label=CATEGORY_LABELS.get(verdict.category, verdict.category),
        refs=task_id or "(无任务标识)",
        message=(message or "")[:COMPOSE_MESSAGE_MAX_CHARS],
        context=ctx_text[:TOTAL_BYTES],
    )
    out = _post_chat(base_url, api_key, model, prompt, COMPOSE_TIMEOUT_S)
    out = (out or "").strip()
    if not out:
        raise ComposeError("empty compose output")
    return out


def minimal_notification(message: str, verdict, task_ref: str = "",
                         session_id: str = "", msg_id: int = 0,
                         workspace: str = "") -> str:
    """LLM 失败降级最小通知(PLAN §6.3): 分类 + 原消息前 500 字 + 指针。"""
    head = (message or "").strip()[:500]
    label = {"critical_error": "严重错误", "clarification": "澄清",
             "task_report": "任务报告", "summary": "汇总小结"}.get(
                 verdict.category, verdict.category)
    lines = [f"【{label}】(降级最小通知{(' ' + task_ref) if task_ref else ''})",
             "",
             "摘要: " + (head[:120] + ("…" if len(head) > 120 else "") or "(空消息)"),
             "",
             "原消息摘录:",
             head,
             "",
             f"指针: msg_id={msg_id} session={session_id or '?'}"
             + (f" workspace={workspace}" if workspace else ""),
             "",
             "(整理模型调用失败, 本条为降级通知; 请到对应 TODO 卡查看详情)"]
    return "\n".join(lines)
