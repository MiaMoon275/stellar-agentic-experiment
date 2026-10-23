from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch

import main


class MainTests(unittest.TestCase):
    def test_runtime_failure_prints_traceback_and_enables_faulthandler(self) -> None:
        output = io.StringIO()
        with (
            patch("main.GameRuntime", side_effect=RuntimeError("test startup failure")),
            patch("main.faulthandler.enable") as enable_fault_handler,
            patch("sys.argv", ["main.py"]),
            redirect_stderr(output),
        ):
            result = main.main()

        self.assertEqual(result, 1)
        enable_fault_handler.assert_called_once()
        self.assertIn("Runtime-Fehler:", output.getvalue())
        self.assertIn("Traceback (most recent call last):", output.getvalue())
        self.assertIn("RuntimeError: test startup failure", output.getvalue())


if __name__ == "__main__":
    unittest.main()
