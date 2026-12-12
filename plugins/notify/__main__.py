"""进程入口 `python3 -m notify` (plugins/notify/start.sh 经 loader 拉起)。

初始化运行日志 handler(落点不可写 fail-open 回 stderr, 照抄 cli.py:146-157);
进入 runner.loop(); 顶层异常记日志后 5s 重启循环 —— 进程自身永不因业务
异常退出(watchdog 只是最后兜底)。
"""
from __future__ import annotations

import os
import sys
import time


def main() -> int:
    from .channels import runtime_logger
    from .runner import loop

    log = runtime_logger()
    log.info("[entry] plugins/notify starting (pid=%s)", os.getpid())
    while True:
        try:
            loop()
            return 0
        except KeyboardInterrupt:
            log.info("[entry] interrupted, exiting")
            return 0
        except Exception as e:
            log.info("[entry] loop crashed: %s: %s — restarting in 5s",
                     type(e).__name__, e)
            try:
                print(f"[notify] loop crashed: {e}; restarting in 5s",
                      file=sys.stderr)
            except Exception:
                pass
            time.sleep(5)


if __name__ == "__main__":
    sys.exit(main())
