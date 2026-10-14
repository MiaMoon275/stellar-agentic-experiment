import json
import tempfile
import unittest
from pathlib import Path

from game.video_config import VideoConfig, load_video_config


class VideoConfigTests(unittest.TestCase):
    def test_missing_or_invalid_file_defaults_vsync_to_off(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "video_settings.json"
            self.assertEqual(load_video_config(config_path), VideoConfig(vsync=False))
            config_path.write_text("{invalid", encoding="utf-8")
            self.assertEqual(load_video_config(config_path), VideoConfig(vsync=False))

    def test_loads_vsync_setting_and_rejects_non_boolean_values(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "video_settings.json"
            config_path.write_text(json.dumps({"vsync": True}), encoding="utf-8")
            self.assertEqual(load_video_config(config_path), VideoConfig(vsync=True))
            config_path.write_text(json.dumps({"vsync": "true"}), encoding="utf-8")
            self.assertEqual(load_video_config(config_path), VideoConfig(vsync=False))


if __name__ == "__main__":
    unittest.main()
