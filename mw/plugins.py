"""plugins loader — 平台启动时按 enabled.json 扫描 plugins/ 并逐个拉起启用插件。

PLUGIN-ARCH §3.4 (docs/PLUGIN-ARCH.md, 链 plugin-arch s2 唯一依据):

- 调用点: deploy/main_entry.sh 在 env 导出与依赖探测之后、各 watchdog 之前
  一次性调用 (`python3 -m mw.plugins || echo ...`)。入口脚本每容器生命周期
  只跑一次, loader 是「扫描→拉起→退出」的一次性进程, 天然无重入问题。
- 路径解析: 插件根 = env MW_PLUGINS_DIR > <repo_root>/plugins
  (repo_root = 本文件上一级)。env 覆盖 = 隔离旁路测试的注入点。
- 回退策略 = 四层降级, 全部朝同一方向 (平台启动永远不受插件影响):
  1. 清单级: enabled.json 缺失/坏/非数组 → warning + 零插件启动;
  2. 插件级: 每插件一个统一 try/except (无任何插件名特判), except 内只有
     「留痕 + continue」—— 目录缺失/plugin.json 缺失或坏/字段坏/name 不
     匹配/依赖未启/spawn 失败 全部落进同一 except;
  3. loader 级: 最外层 except → 恒 return 0;
  4. 入口脚本再加 `|| echo` 一层。
- 依赖处理: 单遍按清单顺序, 依赖必须列在依赖者之前 (清单顺序 = 启动顺序);
  依赖未启动 → 跳过。不做拓扑排序 (PLUGIN-ARCH §5 D5)。
- 运行期崩溃: loader 不管 (无 watchdog, §5 D3)。插件进程自带韧性归插件
  自己 (notify 内部已有 5s 业务重启循环)。

plugin.json 契约 (§3.2): name (必填, 须等于目录名) / start (必填, 非空相对
路径) / config (可缺省, loader 不解析内容, 原样留给插件自读) / depends
(可缺省, 字符串数组)。未知字段忽略 (向前兼容)。

日志: 决策流走 stdout (容器日志); 插件进程输出 → ${MW_HOME}/logs/plugins/
<name>.log (追加; 目录建不出来降级 DEVNULL + warning)。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def plugins_root() -> Path:
    """插件根: env MW_PLUGINS_DIR > <repo_root>/plugins。"""
    env = os.environ.get("MW_PLUGINS_DIR")
    if env:
        return Path(env)
    return Path(__file__).resolve().parent.parent / "plugins"


def _plugin_log_file(name: str):
    """插件进程输出日志文件; 目录建不出来 ⇒ None (调用方降级 DEVNULL)。"""
    try:
        log_dir = Path(os.environ.get("MW_HOME", "/mw_data")) / "logs" / "plugins"
        log_dir.mkdir(parents=True, exist_ok=True)
        return open(log_dir / f"{name}.log", "ab")
    except OSError as e:
        print(f"[plugins] warning: plugin log open failed "
              f"({type(e).__name__}: {e}), falling back to DEVNULL",
              file=sys.stderr)
        return None


def main() -> int:
    """扫描并拉起启用插件; 恒 return 0 — 平台启动永不因插件受阻。"""
    try:
        plugins_dir = plugins_root()
        print(f"[plugins] scan {plugins_dir}")
        if not plugins_dir.is_dir():
            print("[plugins] plugins dir not present, nothing to start")
            return 0

        manifest_path = plugins_dir / "enabled.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            print(f"[plugins] warning: enabled.json unusable "
                  f"({type(e).__name__}), starting zero plugins")
            return 0
        if not isinstance(manifest, list):
            print("[plugins] warning: enabled.json is not an array, "
                  "starting zero plugins")
            return 0

        started: set[str] = set()
        skipped = 0
        for name in manifest:
            if not isinstance(name, str):
                skipped += 1
                print(f"[plugins] skip {name!r}: not a string")
                continue
            if name in started:
                continue  # 清单重复项防双拉
            try:
                pdir = plugins_dir / name
                cfg = json.loads((pdir / "plugin.json").read_text(encoding="utf-8"))
                if not isinstance(cfg, dict):
                    raise ValueError("plugin.json is not an object")
                if cfg.get("name") != name:
                    raise ValueError(
                        f"name {cfg.get('name')!r} != directory {name!r}")
                start = cfg.get("start")
                if not isinstance(start, str) or not start.strip():
                    raise ValueError("missing or empty start script")
                deps = cfg.get("depends", [])
                if not isinstance(deps, list):
                    raise ValueError("depends is not a list")
                missing = [d for d in deps if d not in started]
                if missing:
                    raise ValueError(f"dependencies not started: {missing}")
                script = pdir / start
                if not script.is_file():
                    raise FileNotFoundError(f"start script missing: {start}")

                env = {**os.environ,
                       "PLUGIN_DIR": str(pdir),
                       "PYTHONPATH": str(plugins_dir) + (
                           os.pathsep + os.environ["PYTHONPATH"]
                           if os.environ.get("PYTHONPATH") else "")}
                log = _plugin_log_file(name)
                try:
                    subprocess.Popen(
                        ["sh", str(script)],
                        cwd=str(pdir), env=env,
                        stdout=log if log is not None else subprocess.DEVNULL,
                        stderr=log if log is not None else subprocess.DEVNULL,
                        start_new_session=True)  # 脱离 loader 生命周期
                finally:
                    if log is not None:
                        log.close()
                started.add(name)
                print(f"[plugins] started {name}")
            except Exception as e:
                skipped += 1
                print(f"[plugins] skip {name}: {type(e).__name__}: {e}")

        print(f"[plugins] done: started={len(started)} skipped={skipped}")
    except Exception as e:
        print(f"[plugins] loader error (non-fatal): {type(e).__name__}: {e}",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())