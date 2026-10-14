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
                        "joystick_visual_scale": 1.5,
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
        self.assertEqual(config.joystick_visual_scale, 1.5)

    def test_numeric_settings_are_clamped_and_invalid_key_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "userconfig.json"
            config_path.write_text(
                json.dumps(
                    {
                        "joystick_opacity": 2.0,
                        "joystick_visual_scale": 0.1,
                        "auto_level_toggle_key": " ",
                        "travel_toggle_key": " ",
                        "emergency_stop_key": 1,
                    }
                ),
                encoding="utf-8",
            )
            config = load_user_config(config_path)

        self.assertEqual(config.joystick_opacity, 1.0)
        self.assertEqual(config.joystick_visual_scale, 0.5)
        self.assertEqual(config.auto_level_toggle_key, "num_lock")
        self.assertEqual(config.travel_toggle_key, "t")
        self.assertEqual(config.emergency_stop_key, "c")


if __name__ == "__main__":
    unittest.main()
