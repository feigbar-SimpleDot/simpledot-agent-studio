"""通知渠道抽象 (PLAN §7, 红线 6)。

NotifyChannel ABC + CHANNELS 注册表; 本期唯一实现 LogChannel
(RotatingFileHandler 5MiB×3, 照抄 cli.py:146-157 参数)。
新增渠道 = 新实现 + append 注册; 扫描/判定/整理代码零渠道感知(F2)。
"""
from __future__ import annotations

import logging
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler

CATEGORY_LABELS = {
    "critical_error": "严重错误",
    "clarification": "澄清",
    "task_report": "任务报告",
    "summary": "汇总小结",
}

# T-2: 兜底识别集 = 中文标签 ∪ 英文枚举值。整理模板历史上注入英文枚举时
# LLM 会输出 `【task_report】`, 旧兜底只认中文 ⇒ 双标签残留。
_CATEGORY_TOKENS = frozenset(CATEGORY_LABELS) | frozenset(CATEGORY_LABELS.values())


def _has_category_label(body: str) -> bool:
    """首行是否已含任一分类标签 `【X】`(X ∈ 中文标签 ∪ 英文枚举)。"""
    first = body.lstrip().split("\n", 1)[0].lstrip()
    if not first.startswith("【"):
        return False
    end = first.find("】")
    return 0 < end and first[1:end].strip() in _CATEGORY_TOKENS


@dataclass
class Notification:
    ts: str            # ISO8601 UTC
    category: str      # summary|clarification|task_report|critical_error
    task_ref: str      # "t_xxxxxxxx" 或 "msg:123"(无任务标识时)
    message_id: int
    markdown: str      # 正文(含 §6.4 骨架标题行)


class NotifyChannel(ABC):
    name: str

    @abstractmethod
    def send(self, n: Notification) -> None:
        """发送一条通知; 失败抛异常, 由 runner 逐渠道捕获(单渠道失败不阻断)。"""


def _rotating_handler(path: str) -> RotatingFileHandler:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    h = RotatingFileHandler(path, maxBytes=5 * 1024 * 1024,
                            backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    return h


def notification_log_path() -> str:
    from .config import log_dir
    return os.path.join(log_dir(), "notify-plugin.log")


class LogChannel(NotifyChannel):
    """日志渠道: 独立文件 notify-plugin.log, 一条通知一条记录(F1)。"""

    name = "log"

    def __init__(self, path: str | None = None):
        self.path = path or notification_log_path()
        self._logger: logging.Logger | None = None

    def _log(self) -> logging.Logger:
        if self._logger is None:
            lg = logging.getLogger("notify-plugin")
            lg.propagate = False
            if not lg.handlers:
                lg.addHandler(_rotating_handler(self.path))
            lg.setLevel(logging.INFO)
            self._logger = lg
        return self._logger

    def send(self, n: Notification) -> None:
        # markdown 首行按 PLAN §6.2 骨架已含【分类】标签, 此处不再重复拼接
        # (S-3 去重); header 行 [category] 已承载分类信息。
        header = (f"[{n.category}] task={n.task_ref} msg_id={n.message_id} "
                  f"ts={n.ts}")
        body = n.markdown
        label = CATEGORY_LABELS.get(n.category)
        if label and not _has_category_label(body):
            body = f"【{label}】{body}"  # 兜底: 正文缺标签时补, 永不双拼
        self._log().info("%s\n%s", header, body)


# 唯一注册点; 新渠道 = 新实现 + append(F2 结构验收证据)
CHANNELS: list[NotifyChannel] = [LogChannel()]


def runtime_logger() -> logging.Logger:
    """运行日志(logger notify-plugin-runtime, 与通知日志物理分离, PLAN §7)。

    落点不可写 ⇒ fail-open 回 stderr(照抄 cli.py:146-157 语义)。
    """
    lg = logging.getLogger("notify-plugin-runtime")
    lg.propagate = False
    if not lg.handlers:
        try:
            from .config import log_dir
            lg.addHandler(_rotating_handler(
                os.path.join(log_dir(), "notify-plugin-runtime.log")))
        except OSError:
            import sys
            h = logging.StreamHandler(sys.stderr)
            h.setFormatter(logging.Formatter(
                "%(asctime)s %(levelname)s %(name)s %(message)s"))
            lg.addHandler(h)
    lg.setLevel(logging.INFO)
    return lg
