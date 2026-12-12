"""Settings management for mw (issue#272 C3).

Reads from console's SETTINGS_DEFAULTS and settings.json, with fallback to env vars.
"""
import os
import json
from pathlib import Path
from typing import Any

# Settings file path (same as console.py)
SETTINGS_PATH = Path(os.environ.get('MW_SETTINGS', '/mw_data/settings.json'))


def get_setting(key: str, default: Any = None) -> Any:
    """Get a setting value, reading from settings.json with fallback to env.
    
    C3 implementation: reads from console's settings.json (the same file that
    api_settings_get reads), with env var fallback for ops override.
    """
    # Try to read from settings.json
    try:
        if SETTINGS_PATH.exists():
            settings = json.loads(SETTINGS_PATH.read_text())
            if key in settings:
                return settings[key]
    except (OSError, json.JSONDecodeError, KeyError):
        pass  # Fall through to env/default
    
    # Fallback to env vars for ops override
    if key == "max_parallel_runs":
        return int(os.environ.get("MW_MAX_PARALLEL_RUNS", default or 1))
    
    # Generic fallback
    return default
