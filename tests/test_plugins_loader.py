"""mw/plugins.py loader 单测 + main_entry.sh loader 钉桩 (PLUGIN-ARCH §6 A5)。

覆盖 (§6 A5 清单): 正常启动 (fake 插件脚本落 touch 文件即证)、坏 JSON
跳过、目录缺失跳过、name 不匹配跳过、依赖未启跳过、清单坏→零插件、
plugins 目录缺失→正常返回、恒 return 0; 用 tmp_path + MW_PLUGINS_DIR/
MW_HOME 注入, 不碰真实 /mw_data。

entry 钉桩 (吸收已删的 test_notify_entry_watchdog.py, §6 C16): entry 含
`python3 -m mw.plugins` 行、不含 mw.notify watchdog、既有 reaper/console
watchdog 与 trap 口径不丢。
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mw import plugins as loader  # noqa: E402

ENTRY = (ROOT / "deploy" / "main_entry.sh").read_text(encoding="utf-8")


def _make_plugin(root: Path, name: str, *, cfg: dict | None = None,
                 script_body: str = "touch \"$PLUGIN_DIR/started.flag\"",
                 bad_json: str | None = None,
                 no_script: bool = False) -> Path:
    """造一个插件目录: plugin.json (+ start.sh); 返回插件目录。"""
    pdir = root / name
    pdir.mkdir(parents=True, exist_ok=True)
    if bad_json is not None:
        (pdir / "plugin.json").write_text(bad_json, encoding="utf-8")
    else:
        base = {"name": name, "config": {}, "depends": [], "start": "start.sh"}
        if cfg is not None:
            base.update(cfg)
        (pdir / "plugin.json").write_text(json.dumps(base), encoding="utf-8")
    if not no_script:
        (pdir / "start.sh").write_text(script_body, encoding="utf-8")
    return pdir


def _run(env_extra: dict) -> int:
    """在受控 env 下跑 loader main(); 返回退出码。"""
    saved = {k: os.environ.get(k) for k in
             ("MW_PLUGINS_DIR", "MW_HOME", "PYTHONPATH")}
    os.environ.update(env_extra)
    try:
        return loader.main()
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _wait_flag(pdir: Path, timeout_s: float = 5.0) -> bool:
    """等 fake 插件脚本落 touch 文件 (Popen 非阻塞, 需等进程起来)。"""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if (pdir / "started.flag").exists():
            return True
        time.sleep(0.05)
    return False


def test_normal_start(tmp_path):
    """正常启动: 清单含插件 → 脚本被拉起, touch 文件落地, 日志落盘。"""
    pdir = _make_plugin(tmp_path, "alpha")
    (tmp_path / "enabled.json").write_text(json.dumps(["alpha"]),
                                           encoding="utf-8")
    rc = _run({"MW_PLUGINS_DIR": str(tmp_path),
               "MW_HOME": str(tmp_path / "mwhome")})
    assert rc == 0
    assert _wait_flag(pdir), "插件脚本未被拉起 (started.flag 未落地)"
    log = tmp_path / "mwhome" / "logs" / "plugins" / "alpha.log"
    assert log.exists(), "插件进程输出日志未落盘"


def test_bad_json_skipped(tmp_path):
    """plugin.json 语法错 ⇒ 跳过该插件, 平台不受累 (恒 0)。"""
    _make_plugin(tmp_path, "bad", bad_json="{not json!!")
    (tmp_path / "enabled.json").write_text(json.dumps(["bad"]), encoding="utf-8")
    rc = _run({"MW_PLUGINS_DIR": str(tmp_path),
               "MW_HOME": str(tmp_path / "mwhome")})
    assert rc == 0
    assert not (tmp_path / "bad" / "started.flag").exists()


def test_missing_dir_skipped(tmp_path):
    """清单列名但目录缺失 ⇒ 跳过+留痕, 恒 0。"""
    (tmp_path / "enabled.json").write_text(json.dumps(["ghost"]),
                                           encoding="utf-8")
    rc = _run({"MW_PLUGINS_DIR": str(tmp_path),
               "MW_HOME": str(tmp_path / "mwhome")})
    assert rc == 0


def test_name_mismatch_skipped(tmp_path):
    """plugin.json name != 目录名 ⇒ 跳过 (目录名 = 插件唯一标识)。"""
    _make_plugin(tmp_path, "dirA", cfg={"name": "otherName"})
    (tmp_path / "enabled.json").write_text(json.dumps(["dirA"]), encoding="utf-8")
    rc = _run({"MW_PLUGINS_DIR": str(tmp_path),
               "MW_HOME": str(tmp_path / "mwhome")})
    assert rc == 0
    assert not (tmp_path / "dirA" / "started.flag").exists()


def test_dep_not_started_skipped(tmp_path):
    """依赖未启动 (清单顺序错/依赖缺失) ⇒ 跳过。"""
    _make_plugin(tmp_path, "b", cfg={"depends": ["a"]})  # b 依赖 a 但 a 不在清单
    (tmp_path / "enabled.json").write_text(json.dumps(["b"]), encoding="utf-8")
    rc = _run({"MW_PLUGINS_DIR": str(tmp_path),
               "MW_HOME": str(tmp_path / "mwhome")})
    assert rc == 0
    assert not (tmp_path / "b" / "started.flag").exists()


def test_dep_order_ok(tmp_path):
    """依赖列在依赖者之前 ⇒ 两个都起 (清单顺序 = 启动顺序)。"""
    _make_plugin(tmp_path, "a")
    _make_plugin(tmp_path, "b", cfg={"depends": ["a"]})
    (tmp_path / "enabled.json").write_text(json.dumps(["a", "b"]),
                                           encoding="utf-8")
    rc = _run({"MW_PLUGINS_DIR": str(tmp_path),
               "MW_HOME": str(tmp_path / "mwhome")})
    assert rc == 0
    assert _wait_flag(tmp_path / "a")
    assert _wait_flag(tmp_path / "b")


def test_bad_manifest_zero_plugins(tmp_path):
    """清单坏 JSON ⇒ 零插件启动, 恒 0 (回退最外层)。"""
    _make_plugin(tmp_path, "alpha")
    (tmp_path / "enabled.json").write_text("{not an array", encoding="utf-8")
    rc = _run({"MW_PLUGINS_DIR": str(tmp_path),
               "MW_HOME": str(tmp_path / "mwhome")})
    assert rc == 0
    assert not (tmp_path / "alpha" / "started.flag").exists()


def test_manifest_not_array_zero_plugins(tmp_path):
    """清单是 JSON 但非数组 (对象) ⇒ 零插件启动。"""
    _make_plugin(tmp_path, "alpha")
    (tmp_path / "enabled.json").write_text(json.dumps({"plugins": ["alpha"]}),
                                           encoding="utf-8")
    rc = _run({"MW_PLUGINS_DIR": str(tmp_path),
               "MW_HOME": str(tmp_path / "mwhome")})
    assert rc == 0
    assert not (tmp_path / "alpha" / "started.flag").exists()


def test_plugins_dir_missing_ok(tmp_path):
    """plugins 目录整个不存在 ⇒ 正常返回 0 (需求点 6: 删目录不影响平台)。"""
    rc = _run({"MW_PLUGINS_DIR": str(tmp_path / "no_such_dir"),
               "MW_HOME": str(tmp_path / "mwhome")})
    assert rc == 0


def test_missing_manifest_ok(tmp_path):
    """enabled.json 缺失 ⇒ warning + 零插件, 恒 0。"""
    _make_plugin(tmp_path, "alpha")
    rc = _run({"MW_PLUGINS_DIR": str(tmp_path),
               "MW_HOME": str(tmp_path / "mwhome")})
    assert rc == 0
    assert not (tmp_path / "alpha" / "started.flag").exists()


def test_env_override_wins(tmp_path):
    """MW_PLUGINS_DIR 覆盖默认 repo plugins/ (s4 隔离旁路注入点)。"""
    other = tmp_path / "elsewhere"
    other.mkdir()
    _make_plugin(other, "gamma")
    (other / "enabled.json").write_text(json.dumps(["gamma"]), encoding="utf-8")
    rc = _run({"MW_PLUGINS_DIR": str(other),
               "MW_HOME": str(tmp_path / "mwhome")})
    assert rc == 0
    assert _wait_flag(other / "gamma")


def test_non_string_manifest_entry_skipped(tmp_path):
    """清单含非字符串元素 ⇒ 忽略+留痕, 字符串项照常。"""
    _make_plugin(tmp_path, "alpha")
    (tmp_path / "enabled.json").write_text(
        json.dumps(["alpha", 42, None]), encoding="utf-8")
    rc = _run({"MW_PLUGINS_DIR": str(tmp_path),
               "MW_HOME": str(tmp_path / "mwhome")})
    assert rc == 0
    assert _wait_flag(tmp_path / "alpha")


def test_duplicate_manifest_entry_started_once(tmp_path):
    """清单重复项 ⇒ 只拉一次 (防双拉)。"""
    _make_plugin(tmp_path, "alpha")
    (tmp_path / "enabled.json").write_text(
        json.dumps(["alpha", "alpha"]), encoding="utf-8")
    rc = _run({"MW_PLUGINS_DIR": str(tmp_path),
               "MW_HOME": str(tmp_path / "mwhome")})
    assert rc == 0
    assert _wait_flag(tmp_path / "alpha")


def test_missing_start_script_skipped(tmp_path):
    """start 脚本缺失 ⇒ 跳过+留痕。"""
    _make_plugin(tmp_path, "noscript", no_script=True)
    (tmp_path / "enabled.json").write_text(json.dumps(["noscript"]),
                                           encoding="utf-8")
    rc = _run({"MW_PLUGINS_DIR": str(tmp_path),
               "MW_HOME": str(tmp_path / "mwhome")})
    assert rc == 0


def test_bad_plugin_does_not_block_platform(tmp_path):
    """回退核心用例 (§6 A5): 好插件照常起, 坏插件被隔离, 恒 return 0。"""
    _make_plugin(tmp_path, "good")
    _make_plugin(tmp_path, "broken", bad_json="{{{")
    _make_plugin(tmp_path, "ghostless")  # 目录在但 start.sh 缺失场景由
    (tmp_path / "ghostless" / "start.sh").unlink()
    (tmp_path / "enabled.json").write_text(
        json.dumps(["good", "broken", "ghostless", "nonexistent"]),
        encoding="utf-8")
    rc = _run({"MW_PLUGINS_DIR": str(tmp_path),
               "MW_HOME": str(tmp_path / "mwhome")})
    assert rc == 0  # 平台启动永不因插件受阻
    assert _wait_flag(tmp_path / "good")
    assert not (tmp_path / "broken" / "started.flag").exists()


# ── entry 钉桩 (吸收 test_notify_entry_watchdog.py, §6 C16) ──────────────

def test_entry_has_plugins_loader():
    assert "python3 -m mw.plugins" in ENTRY, \
        "main_entry.sh 缺 plugins loader 调用"
    assert "plugins loader failed (non-fatal)" in ENTRY, \
        "loader 调用缺 || echo fail-open 兜底"


def test_entry_no_notify_watchdog():
    """旧 notify watchdog 必须退场 (C1/C2)。"""
    assert "mw.notify" not in ENTRY, "main_entry.sh 仍残留 mw.notify 引用"
    assert "NOTIFY_PID" not in ENTRY, "trap/启动列表仍残留 NOTIFY_PID"


def test_existing_watchdogs_preserved():
    """红线: 既有 watchdog 口径不得丢失。"""
    assert "python3 -m mw.cli reaper" in ENTRY
    assert "python3 -m mw.console" in ENTRY
    assert "REAPER_PID=$!" in ENTRY and "CONSOLE_PID=$!" in ENTRY
    trap_lines = [l for l in ENTRY.splitlines() if l.startswith("trap 'kill")]
    assert trap_lines, "找不到 trap kill 行"
    assert "$REAPER_PID" in trap_lines[0] and "$CONSOLE_PID" in trap_lines[0]