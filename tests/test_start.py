import os, sys, subprocess, tempfile, unittest
from pathlib import Path


class Startup(unittest.TestCase):
    def test_ui_entrypoint(self):
        with tempfile.TemporaryDirectory() as d:
            child = subprocess.run(
                [sys.executable, "desktop.py", "--smoke"],
                timeout=30,
                env=dict(os.environ, QT_QPA_PLATFORM="offscreen", LOCALAPPDATA=d),
            )
            self.assertEqual(child.returncode, 0)

    def test_monitor_ignores_write_attempts(self):
        from watch import Session

        with tempfile.TemporaryDirectory() as d:
            s = Session(Path(d), True)
            s.run("poll")
            for invalid in ["FCLR", "SS", "force", "shutdown", "reset"]:
                with self.assertRaises(ValueError):
                    s.run(invalid)
            self.assertEqual(s.demo.beeper, 1)
