"""issue #262 (2026-12-03) 客户端断连降噪回归锚 — console do_GET/do_POST 外层分支。

背景: 客户端正常断开 (前端轮询 /api/workers/live 断连) 时 wfile.write 抛
BrokenPipeError/ConnectionResetError, 旧行为走外层 `except Exception` 兜底
⇒ logger.exception (ERROR+全栈) 刷屏, 且随后 self._send(500) 对死 socket
再抛。修复后: 外层 except 前新增 `except (BrokenPipeError, ConnectionResetError)`
分支 ⇒ 单行 INFO (含方法与路径), return, 不再 _send(500)。

覆盖 (参照 tests/test_console_short_write.py 先例, 断言真 raise):
  CD1 do_GET + wfile BrokenPipeError → 日志仅 INFO、无 ERROR/traceback、handler 正常返回
  CD2 do_GET + wfile ConnectionResetError → 同上
  CD3 do_POST + wfile BrokenPipeError → 同上
  CD4 断连分支不吞其他异常: wfile 抛 RuntimeError → 仍走 ERROR 兜底 (回归护栏)
"""
from __future__ import annotations
import io
import logging
import os
import sys
from email.message import Message
from pathlib import Path

os.environ.setdefault("API_SERVER_KEY", "test-key")
os.environ.setdefault("MW_GATEWAY_URL", "http://127.0.0.1:1")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mw.console import Handler  # noqa: E402


class DeadWfile:
    """假 wfile: 任何 write 立即抛指定异常, 模拟客户端已断开。"""

    def __init__(self, exc: type[OSError] = BrokenPipeError):
        self.exc = exc
        self.buf = bytearray()

    def write(self, b) -> int:
        raise self.exc("Simulated client disconnect")

    def flush(self) -> None:
        raise self.exc("Simulated client disconnect")


class ExplodingWfile(DeadWfile):
    """假 wfile: write 抛非断连异常 (验证断连分支不吞其他异常)。"""

    def write(self, b) -> int:
        raise RuntimeError("Simulated non-disconnect failure")


def make_handler(path: str, wfile) -> Handler:
    """不经 socket 构造 Handler (照抄 __init__ 后的最小属性面)。"""
    h = Handler.__new__(Handler)
    h.path = path
    h.command = "GET"
    h.request_version = "HTTP/1.1"
    h.requestline = f"GET {path} HTTP/1.1"  # log_request 需要
    h.client_address = ("127.0.0.1", 0)
    h.headers = Message()
    h.headers["Content-Length"] = "0"
    h.rfile = io.BytesIO(b"")
    h.wfile = wfile
    h.close_connection = True
    return h


class LogCapture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


def capture_console_logger():
    """把 mw.console 的 INFO 及以上收进 capture (root 默认 WARNING 会吞 INFO)。"""
    logger = logging.getLogger("mw.console")
    cap = LogCapture()
    old_level, old_prop = logger.level, logger.propagate
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    logger.addHandler(cap)
    return logger, cap, (old_level, old_prop)


def release_console_logger(logger, cap, saved):
    logger.removeHandler(cap)
    logger.setLevel(saved[0])
    logger.propagate = saved[1]


def assert_disconnect_handled(cap: LogCapture, method: str, path: str) -> None:
    """断连场景统一断言: 仅 INFO 单行、无 ERROR、无 traceback、无 500 回写。"""
    errors = [r for r in cap.records if r.levelno >= logging.ERROR]
    assert not errors, f"不应有 ERROR 记录: {[r.getMessage() for r in errors]}"
    infos = [r for r in cap.records if r.levelno == logging.INFO]
    assert len(infos) == 1, f"应恰有 1 条 INFO, 实得 {len(infos)}: " \
        f"{[r.getMessage() for r in infos]}"
    msg = infos[0].getMessage()
    assert f"{method} {path}" in msg, f"INFO 应含方法与路径, 实得: {msg}"
    assert "client disconnected" in msg, f"INFO 应为断连文案, 实得: {msg}"
    assert infos[0].exc_info is None, "断连日志不应带 traceback (exc_info)"


def test_cd1_do_get_broken_pipe_logged_info_only():
    """CD1: do_GET 写 wfile 抛 BrokenPipeError → INFO 单行, handler 正常返回。"""
    h = make_handler("/api/nonexistent", DeadWfile(BrokenPipeError))
    logger, cap, saved = capture_console_logger()
    try:
        result = h.do_GET()  # 不得抛异常
    finally:
        release_console_logger(logger, cap, saved)
    assert result is None
    assert_disconnect_handled(cap, "do_GET", "/api/nonexistent")


def test_cd2_do_get_connection_reset_logged_info_only():
    """CD2: do_GET 写 wfile 抛 ConnectionResetError → 同上。"""
    h = make_handler("/api/workers/live", DeadWfile(ConnectionResetError))
    logger, cap, saved = capture_console_logger()
    try:
        result = h.do_GET()
    finally:
        release_console_logger(logger, cap, saved)
    assert result is None
    assert_disconnect_handled(cap, "do_GET", "/api/workers/live")


def test_cd3_do_post_broken_pipe_logged_info_only():
    """CD3: do_POST 写 wfile 抛 BrokenPipeError → INFO 单行, handler 正常返回。"""
    h = make_handler("/api/nonexistent", DeadWfile(BrokenPipeError))
    h.command = "POST"
    logger, cap, saved = capture_console_logger()
    try:
        result = h.do_POST()
    finally:
        release_console_logger(logger, cap, saved)
    assert result is None
    assert_disconnect_handled(cap, "do_POST", "/api/nonexistent")


def test_cd4_other_exception_still_error_fallback():
    """CD4: wfile 抛非断连异常 → 断连分支不得吞掉, 仍走 ERROR 兜底 (回归护栏)。"""
    h = make_handler("/api/nonexistent", ExplodingWfile())
    logger, cap, saved = capture_console_logger()
    raised = None
    try:
        h.do_GET()
    except RuntimeError as e:
        raised = e  # 兜底里 _send(500) 再次炸出 RuntimeError 属既有行为
    finally:
        release_console_logger(logger, cap, saved)
    assert raised is not None, "非断连异常不得被断连分支静默吞掉"
    errors = [r for r in cap.records if r.levelno >= logging.ERROR]
    assert len(errors) == 1, f"应有 1 条 ERROR 兜底记录, 实得 {len(errors)}"
    assert errors[0].exc_info is not None, "外层兜底应保留 traceback (exception())"
