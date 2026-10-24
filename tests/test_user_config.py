import json
import tempfile
import unittest
from pathlib import Path

from game.user_config import UserConfig, load_user_config


class UserConfigTests(unittest.TestCase):
    def test_missing_or_invalid_file_uses_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "userconfig.json"
            self.assertEqual(load_user_config(config_path), UserConfig())
            config_path.write_text("{invalid", encoding="utf-8")
            self.assertEqual(load_user_config(config_path), UserConfig())

    def test_loads_settings_and_normalizes_key(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "userconfig.json"
            config_path.write_text(
                json.dumps(
                    {
                        "auto_level_enabled": False,
                        "auto_level_toggle_key": " NUM_LOCK ",
                        "travel_toggle_key": " T ",
                        "emergency_stop_key": " C ",
                        "panel_opacity": 0.35,
                        "resolution_width": 1920,
                        "resolution_height": 1080,
                        "window_mode": " BORDERLESS ",
                        "ui_scale": 1.25,
                        "text_scale": 1.5,
                    }
                ),
                encoding="utf-8",
            )
            config = load_user_config(config_path)

        self.assertFalse(config.auto_level_enabled)
        self.assertEqual(config.auto_level_toggle_key, "num_lock")
        self.assertEqual(config.travel_toggle_key, "t")
        self.assertEqual(config.emergency_stop_key, "c")
        self.assertEqual(config.panel_opacity, 0.35)
        self.assertEqual((config.resolution_width, config.resolution_height), (1920, 1080))
        self.assertEqual(config.window_mode, "borderless")
        self.assertEqual(config.ui_scale, 1.25)
        self.assertEqual(config.text_scale, 1.5)

    def test_numeric_settings_are_clamped_and_invalid_key_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "userconfig.json"
            config_path.write_text(
                json.dumps(
                    {
                        "panel_opacity": -1,
                        "auto_level_toggle_key": " ",
                        "travel_toggle_key": " ",
                        "emergency_stop_key": 1,
                        "resolution_width": True,
                        "resolution_height": 99999,
                        "window_mode": "windowed-fullscreen",
                        "ui_scale": 99,
                        "text_scale": False,
                    }
                ),
                encoding="utf-8",
            )
            config = load_user_config(config_path)

        self.assertEqual(config.panel_opacity, 0.0)
        self.assertEqual(config.auto_level_toggle_key, "num_lock")
        self.assertEqual(config.travel_toggle_key, "t")
        self.assertEqual(config.emergency_stop_key, "c")
        self.assertEqual(config.resolution_width, UserConfig().resolution_width)
        self.assertEqual(config.resolution_height, 4320)
        self.assertEqual(config.window_mode, "windowed")
        self.assertEqual(config.ui_scale, 2.0)
        self.assertEqual(config.text_scale, UserConfig().text_scale)

    def test_all_window_modes_are_supported(self) -> None:
        for mode in ("fullscreen", "windowed", "borderless"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                config_path = Path(directory) / "userconfig.json"
                config_path.write_text(json.dumps({"window_mode": mode}), encoding="utf-8")
                self.assertEqual(load_user_config(config_path).window_mode, mode)

    def test_nebula_enabled_setting_is_configurable_and_validated(self) -> None:
        for enabled in (False, True):
            with self.subTest(enabled=enabled), tempfile.TemporaryDirectory() as directory:
                config_path = Path(directory) / "userconfig.json"
                config_path.write_text(
                    json.dumps({"nebula_enabled": enabled}), encoding="utf-8"
                )
                self.assertEqual(load_user_config(config_path).nebula_enabled, enabled)
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "userconfig.json"
            config_path.write_text(
                json.dumps({"nebula_enabled": "yes"}),
                encoding="utf-8",
            )
            self.assertEqual(
                load_user_config(config_path).nebula_enabled, True
            )

    def test_highway_path_lines_default_off_and_require_a_boolean(self) -> None:
        self.assertFalse(UserConfig().highway_path_lines_enabled)
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "userconfig.json"
            for enabled in (False, True):
                with self.subTest(enabled=enabled):
                    config_path.write_text(
                        json.dumps({"highway_path_lines_enabled": enabled}),
                        encoding="utf-8",
                    )
                    self.assertEqual(
                        load_user_config(config_path).highway_path_lines_enabled,
                        enabled,
                    )
            config_path.write_text(
                json.dumps({"highway_path_lines_enabled": "yes"}),
                encoding="utf-8",
            )
            self.assertFalse(
                load_user_config(config_path).highway_path_lines_enabled
            )


if __name__ == "__main__":
    unittest.main()
