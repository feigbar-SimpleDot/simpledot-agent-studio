#!/bin/sh
# plugins/notify 默认启动脚本 (loader 以 sh 拉起, cwd=插件目录,
# PYTHONPATH 已含 plugins 根 — mw/plugins.py §3.4 env 契约)
exec python3 -m notify
