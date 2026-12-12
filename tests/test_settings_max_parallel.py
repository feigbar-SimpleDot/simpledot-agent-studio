"""Test suite for issue#272-C3: max_parallel_runs settings validation and UI."""
import pytest
import json
import os
from pathlib import Path


class TestMaxParallelRunsValidation:
    """Test max_parallel_runs validation in api_settings_save."""
    
    def test_valid_values_1_to_8(self, tmp_path, monkeypatch):
        """Test that values 1-8 are accepted."""
        import mw.console as console_module
        
        # Monkeypatch SETTINGS to use tmp_path
        settings_file = tmp_path / "settings.json"
        monkeypatch.setattr(console_module, "SETTINGS", settings_file)
        
        from mw.console import SETTINGS_DEFAULTS, api_settings_save
        
        # Test all valid values
        for n in range(1, 9):
            payload = {"max_parallel_runs": n}
            result = api_settings_save(payload)
            assert result["settings"]["max_parallel_runs"] == n
    
    def test_invalid_zero_rejected(self, tmp_path, monkeypatch):
        """Test that 0 is rejected."""
        import mw.console as console_module
        settings_file = tmp_path / "settings.json"
        monkeypatch.setattr(console_module, "SETTINGS", settings_file)
        
        from mw.console import api_settings_save
        
        payload = {"max_parallel_runs": 0}
        with pytest.raises(ValueError, match="必须在 1..8 范围内"):
            api_settings_save(payload)
    
    def test_invalid_negative_rejected(self, tmp_path, monkeypatch):
        """Test that negative values are rejected."""
        import mw.console as console_module
        settings_file = tmp_path / "settings.json"
        monkeypatch.setattr(console_module, "SETTINGS", settings_file)
        
        from mw.console import api_settings_save
        
        payload = {"max_parallel_runs": -1}
        with pytest.raises(ValueError, match="必须在 1..8 范围内"):
            api_settings_save(payload)
    
    def test_invalid_nine_rejected(self, tmp_path, monkeypatch):
        """Test that 9 is rejected (exceeds hard limit)."""
        import mw.console as console_module
        settings_file = tmp_path / "settings.json"
        monkeypatch.setattr(console_module, "SETTINGS", settings_file)
        
        from mw.console import api_settings_save
        
        payload = {"max_parallel_runs": 9}
        with pytest.raises(ValueError, match="必须在 1..8 范围内"):
            api_settings_save(payload)
    
    def test_invalid_non_integer_rejected(self, tmp_path, monkeypatch):
        """Test that non-integer values are rejected."""
        import mw.console as console_module
        settings_file = tmp_path / "settings.json"
        monkeypatch.setattr(console_module, "SETTINGS", settings_file)
        
        from mw.console import api_settings_save
        
        # String
        payload = {"max_parallel_runs": "3"}
        with pytest.raises(ValueError, match="必须是整数"):
            api_settings_save(payload)
        
        # Float
        payload = {"max_parallel_runs": 3.5}
        with pytest.raises(ValueError, match="必须是整数"):
            api_settings_save(payload)
        
        # Boolean (should be rejected even though bool is subclass of int)
        payload = {"max_parallel_runs": True}
        with pytest.raises(ValueError, match="必须是整数"):
            api_settings_save(payload)
    
    def test_default_value_is_one(self):
        """Test that default value is 1 (Q1: zero-config = serial semantics)."""
        from mw.console import SETTINGS_DEFAULTS
        
        assert SETTINGS_DEFAULTS["max_parallel_runs"] == 1
        assert isinstance(SETTINGS_DEFAULTS["max_parallel_runs"], int)


class TestSettingsGet:
    """Test api_settings_get merges defaults correctly."""
    
    def test_get_includes_max_parallel_runs(self, monkeypatch):
        """Test that api_settings_get returns max_parallel_runs."""
        import mw.console as console_module
        
        # Use non-existent file to test default merge
        settings_file = console_module.SETTINGS
        monkeypatch.setattr(console_module, "SETTINGS", settings_file)
        
        from mw.console import api_settings_get, SETTINGS_DEFAULTS
        
        result = api_settings_get()
        settings = result["settings"]
        
        # Should have the key
        assert "max_parallel_runs" in settings
        
        # Should have default value if not in settings.json
        assert settings["max_parallel_runs"] == SETTINGS_DEFAULTS["max_parallel_runs"]
    
    def test_get_merges_with_existing_settings(self, tmp_path, monkeypatch):
        """Test that api_settings_get merges defaults with existing settings.json."""
        # Create a temporary settings file
        settings_file = tmp_path / "settings.json"
        existing_settings = {
            "default_timeout_seconds": 3600,
            "max_parallel_runs": 4
        }
        settings_file.write_text(json.dumps(existing_settings))
        
        # Monkeypatch SETTINGS path
        import mw.console as console_module
        monkeypatch.setattr(console_module, "SETTINGS", settings_file)
        
        from mw.console import api_settings_get
        
        result = api_settings_get()
        settings = result["settings"]
        
        # Should have merged values
        assert settings["max_parallel_runs"] == 4
        assert settings["default_timeout_seconds"] == 3600


class TestI18nSymmetry:
    """Test that i18n keys are symmetric between en and zh-cn."""
    
    def test_max_parallel_runs_keys_exist(self):
        """Test that all required i18n keys exist in both locales."""
        from pathlib import Path
        import json
        
        en_path = Path('/share_workspace/projects/simpledot-agent-studio/repo/ui/src/i18n/locales/en.json')
        zh_path = Path('/share_workspace/projects/simpledot-agent-studio/repo/ui/src/i18n/locales/zh-cn.json')
        
        en_data = json.loads(en_path.read_text())
        zh_data = json.loads(zh_path.read_text())
        
        # Check specific keys
        required_keys = [
            ('settings', 'group', 'parallel'),
            ('settings', 'invalid_max_parallel'),
            ('settings', 'row', 'max_parallel_runs_label'),
            ('settings', 'row', 'max_parallel_runs_hint'),
        ]
        
        for key_path in required_keys:
            # Check en
            obj = en_data
            for key in key_path:
                assert key in obj, f"Missing key in en.json: {key_path}"
                obj = obj[key]
            
            # Check zh
            obj = zh_data
            for key in key_path:
                assert key in obj, f"Missing key in zh-cn.json: {key_path}"
                obj = obj[key]
    
    def test_no_orphan_keys(self):
        """Test that there are no orphan keys (keys in one locale but not the other)."""
        from pathlib import Path
        import json
        
        en_path = Path('/share_workspace/projects/simpledot-agent-studio/repo/ui/src/i18n/locales/en.json')
        zh_path = Path('/share_workspace/projects/simpledot-agent-studio/repo/ui/src/i18n/locales/zh-cn.json')
        
        en_data = json.loads(en_path.read_text())
        zh_data = json.loads(zh_path.read_text())
        
        def get_keys(obj, prefix=''):
            keys = set()
            for k, v in obj.items():
                full_key = f"{prefix}.{k}" if prefix else k
                if isinstance(v, dict):
                    keys.update(get_keys(v, full_key))
                else:
                    keys.add(full_key)
            return keys
        
        en_keys = get_keys(en_data.get('settings', {}), 'settings')
        zh_keys = get_keys(zh_data.get('settings', {}), 'settings')
        
        en_only = en_keys - zh_keys
        zh_only = zh_keys - en_keys
        
        assert len(en_only) == 0, f"Keys only in en.json: {sorted(en_only)}"
        assert len(zh_only) == 0, f"Keys only in zh-cn.json: {sorted(zh_only)}"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
