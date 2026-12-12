"""PLUGIN-ARCH s2 守护: notify 配置键已随插件迁出设置页。

旧守护 (notify-plugin 链, notify 4 键在 SETTINGS_DEFAULTS + UI 分组) 已随
PLUGIN-ARCH §4.2 退场: 平台不再认识插件的配置项 (做减法, 需求点 6 解耦)。
本文件反转守护方向:

  S1  SETTINGS_DEFAULTS 不含任何 notify_* 键 (平台不认识插件配置);
  S2  保存 notify_* 键 ⇒ 未知配置项 ValueError (类型闸既有通道);
  S3  ui locale 双语均无 notify 设置键, 且两语 settings 子树 parity 不破;
  S4  SettingsView 不渲染 notify 分组/键。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from unittest import mock

os.environ.setdefault("API_SERVER_KEY", "test-key")
os.environ.setdefault("MW_GATEWAY_URL", "http://127.0.0.1:1")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import mw.console as console  # noqa: E402

NOTIFY_KEYS = [
    "notify_plugin_enabled",
    "notify_scan_interval_seconds",
    "notify_confidence_threshold",
    "notify_llm_model",
]


def test_s1_settings_defaults_have_no_notify_keys():
    for k in NOTIFY_KEYS:
        assert k not in console.SETTINGS_DEFAULTS, \
            f"{k} 不应再在 SETTINGS_DEFAULTS (PLUGIN-ARCH §4.2 插件配置解耦)"


def test_s2_save_notify_key_rejected(tmp_path=None):
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        sp = Path(d) / "settings.json"
        with mock.patch.object(console, "SETTINGS", str(sp)):
            try:
                console.api_settings_save({"notify_plugin_enabled": True})
                raised = False
            except ValueError:
                raised = True
            assert raised, "notify_* 键应被未知配置项闸拒绝"


def _flat(d, p=""):
    out = {}
    for k, v in d.items():
        kk = f"{p}.{k}" if p else k
        if isinstance(v, dict):
            out.update(_flat(v, kk))
        else:
            out[kk] = v
    return out


def test_s3_locale_parity_and_no_notify_keys():
    en = json.loads((ROOT / "ui" / "src" / "i18n" / "locales" / "en.json")
                    .read_text(encoding="utf-8"))
    zh = json.loads((ROOT / "ui" / "src" / "i18n" / "locales" / "zh-cn.json")
                    .read_text(encoding="utf-8"))
    fe, fz = _flat(en), _flat(zh)
    assert set(fe) == set(fz), "React locales en/zh key 集合不等"
    for tag, flat in (("en", fe), ("zh", fz)):
        for k in NOTIFY_KEYS:
            assert f"settings.row.{k}_label" not in flat, \
                f"{tag} 不应再有 {k} 设置键文案"
        assert "settings.group.notify" not in flat, \
            f"{tag} 不应再有 settings.group.notify 分组标题"


def test_s4_settings_view_no_notify_group():
    src = (ROOT / "ui" / "src" / "views" / "SettingsView.jsx") \
        .read_text(encoding="utf-8")
    for k in NOTIFY_KEYS:
        assert f"'{k}'" not in src, f"SettingsView 不应再渲染 {k}"
    assert "settings.group.notify" not in src