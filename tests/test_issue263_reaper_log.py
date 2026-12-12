"""issue #263 守护: reaper 独立日志 —— run_loop 零 print (全走 log.info,
文案不变); cmd_reaper 进程入口挂 RotatingFileHandler → ${MW_HOME}/logs/
reaper.log (5 MiB × 3), mw.reaper 既有 stderr handler 保留。
"""
import inspect
import logging
from logging.handlers import RotatingFileHandler

from mw import cli as cli_mod
from mw import reaper as reaper_mod


def test_run_loop_has_no_print():
    src = inspect.getsource(reaper_mod.run_loop)
    assert "print(" not in src
    assert "log.info(" in src


def test_reaper_file_handler_writes_rotating_log(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_mod, "BASE", tmp_path)
    logger = logging.getLogger("mw.reaper")
    before = list(logger.handlers)
    try:
        cli_mod._attach_reaper_file_handler()
        added = [h for h in logger.handlers if h not in before]
        assert len(added) == 1
        h = added[0]
        assert isinstance(h, RotatingFileHandler)
        assert h.maxBytes == 5 * 1024 * 1024
        assert h.backupCount == 3
        # 既有 stderr handler 保留 (docker logs 不回归)
        assert any(isinstance(x, logging.StreamHandler)
                   and not isinstance(x, logging.FileHandler)
                   for x in logger.handlers)
        logger.info("[reaper] probe-line-263")
        h.flush()
    finally:
        for h in [x for x in logger.handlers if x not in before]:
            logger.removeHandler(h)
            h.close()
    logf = tmp_path / "logs" / "reaper.log"
    assert logf.exists()
    assert "probe-line-263" in logf.read_text()


def test_file_handler_attached_in_cmd_reaper_not_module_level():
    # 落点在 cmd_reaper 函数体内 (console 进程也 import mw.reaper,
    # 模块级挂 handler 会让两进程共写 reaper.log)
    assert "_attach_reaper_file_handler()" in inspect.getsource(
        cli_mod.cmd_reaper)
    cli_src = inspect.getsource(cli_mod)
    # 模块级 (def 之外) 不得调用挂接
    module_level = [ln for ln in cli_src.splitlines()
                    if ln.startswith("_attach_reaper_file_handler()")]
    assert not module_level
