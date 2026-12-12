"""配置解析 (PLUGIN-ARCH §4.2): plugin.json config > env > 内置默认。

插件配置文件 plugin.json 成为配置项的唯一文件真源 (与包同目录, 自包含);
env NOTIFY_* 保留为部署/测试注入点。每 tick 重读 ⇒ 编辑 plugin.json
重启容器后生效 (激活权在 plugins/enabled.json, 无运行时热开关 —
PLUGIN-ARCH §4.4)。

安全(H2): api_key 只在内存与请求头出现, 严禁写入任何日志/prompt。
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

# 内置默认(PLUGIN-ARCH §3.2 plugin.json 实例同口径)
DEFAULT_INTERVAL_S = 60
DEFAULT_THRESHOLD = 0.6
DEFAULT_BATCH_LIMIT = 20

# 钳制区间(PLAN §5.2): 最终钳制在插件读取侧, 配置文件不做范围拒绝
INTERVAL_RANGE = (10, 600)
THRESHOLD_RANGE = (0.0, 1.0)

_ENV_VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


@dataclass
class NotifyConfig:
    interval_s: int = DEFAULT_INTERVAL_S
    threshold: float = DEFAULT_THRESHOLD
    llm_model: str = ""
    batch_limit: int = DEFAULT_BATCH_LIMIT
    warnings: tuple[str, ...] = field(default_factory=tuple)


def plugin_json_path() -> str:
    """插件配置文件路径(与包同目录, 自包含; PLUGIN-ARCH §4.2)。"""
    return str(Path(__file__).resolve().parent / "plugin.json")


def state_db_path() -> str:
    """main 聊天库路径(只读; PLAN §4.1, schedule.py:1085 先例)。"""
    return os.environ.get(
        "MW_NOTIFY_STATE_DB",
        os.path.join(os.environ.get("MW_HERMES_HOME", "/opt/data"), "state.db"))


def state_file_path() -> str:
    """游标文件路径(PLAN §4.3; env 覆盖 = 测试注入点)。"""
    return os.environ.get(
        "MW_NOTIFY_STATE",
        os.path.join(os.environ.get("MW_HOME", "/mw_data"), "notify_state.json"))


def config_yaml_path() -> str:
    """main 自身 hermes 配置(模型连接同源, PLAN D-5)。"""
    return os.environ.get(
        "MW_NOTIFY_CONFIG",
        os.path.join(os.environ.get("HERMES_HOME", "/opt/data"), "config.yaml"))


def ledger_db_path() -> str:
    """mw 账本(任务→workspace 只读解析, PLAN §6.1)。"""
    return os.environ.get(
        "MW_NOTIFY_LEDGER",
        os.path.join(os.environ.get("MW_HOME", "/mw_data"), "ledger.db"))


def log_dir() -> str:
    """插件日志目录(PLAN D-12: ${MW_HOME}/logs, reaper.log 同目录先例)。"""
    return os.path.join(os.environ.get("MW_HOME", "/mw_data"), "logs")


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _coerce_int(v, default: int, rng, warnings: list, key: str) -> int:
    try:
        iv = int(float(v))
    except (TypeError, ValueError):
        warnings.append(f"{key}={v!r} 非数值, 回退默认 {default}")
        return default
    cv = _clamp(iv, rng[0], rng[1])
    if cv != iv:
        warnings.append(f"{key}={iv} 越界, 钳到 {cv}")
    return cv


def _coerce_float(v, default: float, rng, warnings: list, key: str) -> float:
    try:
        fv = float(v)
    except (TypeError, ValueError):
        warnings.append(f"{key}={v!r} 非数值, 回退默认 {default}")
        return default
    cv = _clamp(fv, rng[0], rng[1])
    if cv != fv:
        warnings.append(f"{key}={fv} 越界, 钳到 {cv}")
    return cv


def load() -> NotifyConfig:
    """每 tick 调用一次: plugin.json config > env > 内置默认, 全部带钳制。

    plugin.json 的 config 段是文件真源; 文件缺失/坏 JSON/非对象 ⇒ 穿透
    env/默认(不炸)。loader 不解析 config 内容(PLUGIN-ARCH §3.2), 本函数
    是插件侧自读。
    """
    warnings: list[str] = []
    try:
        with open(plugin_json_path(), "r", encoding="utf-8") as f:
            doc = json.loads(f.read())
        cfg_section = doc.get("config") if isinstance(doc, dict) else None
        plugin_cfg = cfg_section if isinstance(cfg_section, dict) else {}
    except (OSError, json.JSONDecodeError):
        plugin_cfg = {}  # 文件缺失/坏 JSON ⇒ 穿透 env/默认(不炸)

    def pick(key: str, env: str):
        v = plugin_cfg.get(key)
        if v is not None and v != "" and str(v).strip() != "":
            return v
        ev = os.environ.get(env)
        if ev is not None and ev != "":
            return ev
        return None

    interval = _coerce_int(pick("scan_interval_seconds", "NOTIFY_SCAN_INTERVAL"),
                           DEFAULT_INTERVAL_S, INTERVAL_RANGE, warnings,
                           "scan_interval_seconds")
    threshold = _coerce_float(pick("confidence_threshold", "NOTIFY_CONFIDENCE_THRESHOLD"),
                              DEFAULT_THRESHOLD, THRESHOLD_RANGE, warnings,
                              "confidence_threshold")
    llm_model = pick("llm_model", "NOTIFY_LLM_MODEL") or ""
    # T-1: 未设置(None) ⇒ 静默用默认, 不进 _coerce_int(否则每 tick 记
    # warning 刷屏); 设了非数值仍回退默认+warning(S-5 语义保留)。
    _bl_raw = pick("batch_limit", "NOTIFY_BATCH_LIMIT")
    if _bl_raw is None:
        batch_limit = DEFAULT_BATCH_LIMIT
    else:
        batch_limit = _coerce_int(_bl_raw, DEFAULT_BATCH_LIMIT, (1, 1000),
                                  warnings, "batch_limit")
    return NotifyConfig(interval_s=interval,
                        threshold=threshold, llm_model=str(llm_model).strip(),
                        batch_limit=batch_limit,
                        warnings=tuple(warnings))


def _expand_env_str(v):
    """把 "${VAR}" 形式的值用 os.environ 展开(PLAN §5.1)。"""
    if not isinstance(v, str):
        return v
    m = _ENV_VAR_RE.fullmatch(v.strip())
    if m:
        return os.environ.get(m.group(1), "")
    return v


def model_endpoint():
    """解析模型连接: 返回 (base_url, api_key, default_model) 或 None。

    1. $HERMES_HOME/config.yaml `model:` 段(base_url/api_key/default);
    2. env 覆盖 NOTIFY_LLM_BASE_URL / NOTIFY_LLM_API_KEY(部署兜底);
    3. 解析失败 ⇒ None(调用方记 skip, 不崩不计失败)。
    """
    base = api_key = model = ""
    path = config_yaml_path()
    try:
        import yaml
        with open(path, "r", encoding="utf-8") as f:
            doc = yaml.safe_load(f) or {}
        m = doc.get("model") if isinstance(doc, dict) else None
        if isinstance(m, dict):
            base = str(_expand_env_str(m.get("base_url") or "")).strip()
            api_key = str(_expand_env_str(m.get("api_key") or "")).strip()
            model = str(m.get("default") or m.get("model") or "").strip()
    except Exception:
        # yaml 缺失/文件缺/段缺 ⇒ 降级 env 通道(PLAN §2.5 不崩)
        pass
    base = os.environ.get("NOTIFY_LLM_BASE_URL") or base
    api_key = os.environ.get("NOTIFY_LLM_API_KEY") or api_key
    if not base:
        return None
    return (base.rstrip("/"), api_key, model)
