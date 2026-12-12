"""notify-plugin config 测试 (PLUGIN-ARCH §4.2): plugin.json config > env >
内置默认优先级、钳制、config.yaml ${VAR} 展开、缺文件降级。

PLUGIN-ARCH s2 迁移: 配置源从平台 settings.json 切到插件自带 plugin.json
(与包同目录, Path(__file__) 定位); NotifyConfig.enabled 字段已删 (激活权
移交 plugins/enabled.json, loader 决定是否拉起本进程)。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(1, str(ROOT / "plugins"))

import notify.config as cfgmod  # noqa: E402


def _env(**extra):
    """干净 env (PLUGIN-ARCH s2: 配置源在 plugin.json, 不再经 env 注入路径)。"""
    cm = mock.patch.dict(os.environ)
    cm.__enter__()
    for k in ("MW_NOTIFY_STATE_DB", "MW_NOTIFY_STATE",
              "MW_NOTIFY_CONFIG", "MW_HOME", "MW_HERMES_HOME", "HERMES_HOME",
              "NOTIFY_SCAN_INTERVAL", "NOTIFY_CONFIDENCE_THRESHOLD",
              "NOTIFY_LLM_MODEL", "NOTIFY_LLM_BASE_URL",
              "NOTIFY_LLM_API_KEY", "NOTIFY_BATCH_LIMIT"):
        os.environ.pop(k, None)
    os.environ.update({k: str(v) for k, v in extra.items()})
    return cm


def _write_plugin_json(d, config):
    """在 d 下写 plugin.json (config 段), 返回 patcher。"""
    p = Path(d) / "plugin.json"
    p.write_text(json.dumps({"name": "notify", "config": config,
                              "depends": [], "start": "start.sh"}),
                 encoding="utf-8")
    return mock.patch.object(cfgmod, "plugin_json_path", return_value=str(p))


def test_defaults_when_nothing_set():
    with tempfile.TemporaryDirectory() as d:
        with _env(), \
             mock.patch.object(cfgmod, "plugin_json_path",
                               return_value=str(Path(d) / "missing.json")):
            c = cfgmod.load()
            assert not hasattr(c, "enabled")  # 字段已删 (PLUGIN-ARCH §4.2)
            assert c.interval_s == 60
            assert c.threshold == 0.6
            assert c.llm_model == ""


def test_plugin_json_beats_env():
    with tempfile.TemporaryDirectory() as d:
        with _write_plugin_json(
                d, {"scan_interval_seconds": 90,
                    "confidence_threshold": 0.8,
                    "llm_model": "m-file"}), \
             _env(NOTIFY_SCAN_INTERVAL="30",
                  NOTIFY_CONFIDENCE_THRESHOLD="0.1", NOTIFY_LLM_MODEL="m-env"):
            c = cfgmod.load()
            assert c.interval_s == 90
            assert c.threshold == 0.8
            assert c.llm_model == "m-file"


def test_env_fallback_when_plugin_json_empty():
    with tempfile.TemporaryDirectory() as d:
        with _write_plugin_json(d, {"llm_model": ""}), \
             _env(NOTIFY_SCAN_INTERVAL="30"):
            c = cfgmod.load()
            assert c.interval_s == 30


def test_bad_json_penetrates():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "plugin.json"
        p.write_text("{not json!!", encoding="utf-8")
        with _env(), mock.patch.object(cfgmod, "plugin_json_path",
                                            return_value=str(p)):
            c = cfgmod.load()
            assert c.interval_s == 60 and c.threshold == 0.6


def test_clamping_and_type_fallback():
    with tempfile.TemporaryDirectory() as d:
        with _write_plugin_json(
                d, {"scan_interval_seconds": 99999,
                    "confidence_threshold": -3}), _env():
            c = cfgmod.load()
            assert c.interval_s == 600 and c.threshold == 0.0
        with _write_plugin_json(
                d, {"scan_interval_seconds": "abc",
                    "confidence_threshold": "xyz"}), _env():
            c = cfgmod.load()
            assert c.interval_s == 60 and c.threshold == 0.6
            assert len(c.warnings) >= 2


def test_string_number_from_file():
    # 手编 plugin.json 写成字符串 "120" 时仍按数值处理
    with tempfile.TemporaryDirectory() as d:
        with _write_plugin_json(d, {"scan_interval_seconds": "120"}), _env():
            assert cfgmod.load().interval_s == 120


def test_model_endpoint_yaml_var_expansion():
    with tempfile.TemporaryDirectory() as d:
        cfgp = Path(d) / "config.yaml"
        cfgp.write_text(
            "model:\n  base_url: http://192.0.2.7:8731/v1\n"
            "  api_key: ${TEST_NOTIFY_KEY}\n  default: main-model\n",
            encoding="utf-8")
        with _env(MW_NOTIFY_CONFIG=cfgp,
                  TEST_NOTIFY_KEY="sekret"):
            ep = cfgmod.model_endpoint()
            assert ep == ("http://192.0.2.7:8731/v1", "sekret", "main-model")


def test_model_endpoint_env_override_and_missing():
    with tempfile.TemporaryDirectory() as d:
        with _env(MW_NOTIFY_CONFIG=Path(d) / "nope.yaml",
                  NOTIFY_LLM_BASE_URL="http://env-base/v1/",
                  NOTIFY_LLM_API_KEY="envkey"):
            ep = cfgmod.model_endpoint()
            assert ep == ("http://env-base/v1", "envkey", "")
        with _env(MW_NOTIFY_CONFIG=Path(d) / "nope.yaml"):
            assert cfgmod.model_endpoint() is None


def test_paths_env_overrides():
    with tempfile.TemporaryDirectory() as d:
        with _env(MW_HERMES_HOME=d,
                  MW_NOTIFY_STATE_DB="/x/state.db", MW_NOTIFY_STATE="/x/s.json"):
            assert cfgmod.state_db_path() == "/x/state.db"
            assert cfgmod.state_file_path() == "/x/s.json"
        with _env(MW_HERMES_HOME=d):
            assert cfgmod.state_db_path() == os.path.join(d, "state.db")


def test_batch_limit_non_numeric_clamped():
    # S-5: batch_limit 非数值 ⇒ 回退默认+warning, 不抛 ValueError
    with tempfile.TemporaryDirectory() as d:
        with _env(NOTIFY_BATCH_LIMIT="abc"), \
             mock.patch.object(cfgmod, "plugin_json_path",
                               return_value=str(Path(d) / "missing.json")):
            c = cfgmod.load()
            assert c.batch_limit == cfgmod.DEFAULT_BATCH_LIMIT
            assert any("batch_limit" in w for w in c.warnings)
        with _env(NOTIFY_BATCH_LIMIT="99999"), \
             mock.patch.object(cfgmod, "plugin_json_path",
                               return_value=str(Path(d) / "missing.json")):
            assert cfgmod.load().batch_limit == 1000


def test_batch_limit_unset_silent_default():
    # T-1: batch_limit 未设置 ⇒ 静默用默认, warnings 不含 BATCH_LIMIT 条目
    with tempfile.TemporaryDirectory() as d:
        with _env(), \
             mock.patch.object(cfgmod, "plugin_json_path",
                               return_value=str(Path(d) / "missing.json")):
            c = cfgmod.load()
            assert c.batch_limit == cfgmod.DEFAULT_BATCH_LIMIT
            assert not any("batch_limit" in w for w in c.warnings)