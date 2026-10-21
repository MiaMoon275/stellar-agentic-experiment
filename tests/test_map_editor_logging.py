import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "map-editor"))
from editor_logging import create_session_logger, log_event, log_exception


class MapEditorLoggingTests(unittest.TestCase):
    def test_session_log_is_json_lines_with_events_and_exception_context(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            logger, log_path = create_session_logger(temporary_directory)
            try:
                log_event(
                    logger,
                    "modifier",
                    key="Shift_L",
                    pressed=True,
                    mode="map",
                )
                try:
                    raise ValueError("test validation failure")
                except ValueError as error:
                    log_exception(logger, "callback_error", error, mode="map")

                for handler in logger.handlers:
                    handler.flush()
                records = [
                    json.loads(line)
                    for line in log_path.read_text(encoding="utf-8").splitlines()
                ]
            finally:
                for handler in logger.handlers:
                    handler.close()
                    logger.removeHandler(handler)

        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["event"], "modifier")
        self.assertEqual(records[0]["key"], "Shift_L")
        self.assertIn("timestamp", records[0])
        self.assertEqual(records[1]["event"], "callback_error")
        self.assertEqual(records[1]["error"], "ValueError('test validation failure')")
        self.assertIn("ValueError: test validation failure", records[1]["traceback"])


if __name__ == "__main__":
    unittest.main()
