"""d3-nano 判定 (PLAN §5.3 / §5.4 / BRIEF-V2 §2.2)。

ASSET-133 范式: response_format=json_schema(oneOf const 五选项) +
logprobs/top_logprobs, 置信度 = max(token probs)。
失败(超时/非200/网络/解析) ⇒ Verdict(error=...), runner 冻结游标 + 退避(D6)。
传输走 urllib(stdlib), 无 requests 依赖。

D-1 更正(RETEST-V2 §5, fix-v2 卡): 早前上报「端点不支持 logprobs(带则400)」
系误归因——400 实为 response_format 强制校验所致。A/B 实测
(evidence-notify-fixv2-20261207/d1_logprobs_ab.out): response_format
json_schema + logprobs:true + top_logprobs:2 → HTTP 200, logprob 概率质量
可用。请求体已恢复该两参数, 置信度门控恢复工作; 响应缺 logprobs 时仍降级
conf=0.0(容错, 不判 error)。
"""
from __future__ import annotations

import json
import math
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from .prompts import CLASSIFY_INSTRUCTION, CLASSIFY_MAX_CHARS, CLASSIFY_SCHEMA, CLASSIFY_MODEL

CLASSIFY_TIMEOUT_S = 10
VALID_CATEGORIES = ("critical_error", "clarification", "task_report", "summary")
NONE_CATEGORY = "NONE"

# 退避(PLAN §5.3): 连续失败 n ⇒ 跳过 min(60*2^(n-1), 600) 秒内的分类尝试
BACKOFF_BASE_S = 60
BACKOFF_MAX_S = 600


@dataclass
class Verdict:
    category: str = NONE_CATEGORY      # 四类之一 / "NONE"
    confidence: float = 0.0
    error: str | None = None


class Backoff:
    """指数退避 + 限频: fail() 计数, blocked() 判断是否仍在冷却, ok() 清零。"""

    def __init__(self, base_s: int = BACKOFF_BASE_S, max_s: int = BACKOFF_MAX_S):
        self.base_s = base_s
        self.max_s = max_s
        self.n = 0
        self.until = 0.0

    def fail(self, now: float | None = None) -> int:
        now = time.time() if now is None else now
        self.n += 1
        self.until = now + min(self.base_s * (2 ** (self.n - 1)), self.max_s)
        return self.n

    def ok(self) -> None:
        self.n = 0
        self.until = 0.0

    def blocked(self, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        return now < self.until


def _post_json(url: str, body: dict, key: str, timeout: float):
    """POST JSON; 返回 (status, parsed_json)。网络/HTTP 错误抛异常。"""
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    if key:
        req.add_header("Authorization", f"Bearer {key}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = resp.status
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return (e.code, None)
    try:
        return (status, json.loads(raw))
    except json.JSONDecodeError:
        return (status, None)


def _confidence_from_logprobs(choice: dict) -> float | None:
    """max(token probs)(ASSET-133 口径); logprobs 缺失 ⇒ None(按失败处理)。"""
    lp = (choice or {}).get("logprobs") or {}
    toks = lp.get("content") or []
    probs = []
    for t in toks:
        if isinstance(t, dict) and isinstance(t.get("logprob"), (int, float)):
            probs.append(math.exp(t["logprob"]))
    return max(probs) if probs else None


def classify(content: str, cfg, ep) -> Verdict:
    """d3-nano 判定一条消息。ep = (base_url, api_key, default_model)。"""
    base_url, api_key, _ = ep
    msg = (content or "")[:CLASSIFY_MAX_CHARS]
    body = {
        "model": CLASSIFY_MODEL,          # 红线 3: 恒 d3-nano, 不可配
        "messages": [{"role": "user",
                      "content": CLASSIFY_INSTRUCTION.format(message=msg)}],
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "notify_class",
                "description": "这条 main 发出的消息属于四类需要通知用户的分类中的哪一类？都不属于则选 NONE。",
                "schema": CLASSIFY_SCHEMA,
            },
        },
        # D-1: 端点实测支持 logprobs(早前「带则400」为 response_format 校验误归因)
        "logprobs": True,
        "top_logprobs": 2,
    }
    try:
        status, data = _post_json(f"{base_url}/chat/completions", body,
                                  api_key, CLASSIFY_TIMEOUT_S)
    except Exception as e:  # 超时/网络错: 异常全捕获转 error
        return Verdict(error=f"{type(e).__name__}: {e}")
    if status != 200 or not isinstance(data, dict):
        return Verdict(error=f"http {status}")
    try:
        choice = data["choices"][0]
        raw = (choice.get("message") or {}).get("content") or ""
        conf = _confidence_from_logprobs(choice)
    except (KeyError, IndexError, TypeError):
        return Verdict(error="bad response shape")
    try:
        category = json.loads(raw.strip())
    except (json.JSONDecodeError, ValueError):
        # 容错: 模型直接吐裸词(未加引号)时按枚举校验
        category = raw.strip().strip('"')
    if category not in VALID_CATEGORIES + (NONE_CATEGORY,):
        return Verdict(error=f"invalid category {category!r}")
    if conf is None:
        # 容错: 响应缺 logprobs 时降级 0.0(runner 门控对 conf=0 视为无置信信息,
        # 仅按 category 判定), 不判 error、不冻结游标
        conf = 0.0
    return Verdict(category=category, confidence=float(conf))
