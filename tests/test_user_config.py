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
                        "joystick_opacity": 0.4,
                        "panel_opacity": 0.35,
                        "joystick_visual_scale": 1.5,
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
        self.assertEqual(config.joystick_opacity, 0.4)
        self.assertEqual(config.panel_opacity, 0.35)
        self.assertEqual(config.joystick_visual_scale, 1.5)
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
                        "joystick_opacity": 2.0,
                        "panel_opacity": -1,
                        "joystick_visual_scale": 0.1,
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

        self.assertEqual(config.joystick_opacity, 1.0)
        self.assertEqual(config.panel_opacity, 0.0)
        self.assertEqual(config.joystick_visual_scale, 0.5)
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


if __name__ == "__main__":
    unittest.main()
