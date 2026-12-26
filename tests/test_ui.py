"""Offscreen UI exercise. No physical USB or registry changes."""

import os, time, tempfile, unittest, sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from pathlib import Path
from unittest.mock import patch
import desktop as ui
from watch import MODES


class Interface(unittest.TestCase):
    def test_dashboard_and_separate_settings(self):
        app = ui.QApplication.instance() or ui.QApplication([])
        app.setStyle("Fusion")
        app.setStyleSheet(ui.STYLE)
        app.setQuitOnLastWindowClosed(False)

        def wait():
            for _ in range(400):
                app.processEvents()
                if not w.pending:
                    break
                time.sleep(0.01)
            app.processEvents()
            self.assertIsNone(w.pending)

        with tempfile.TemporaryDirectory() as tmp, patch.object(
            ui.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False
        ):
            w = ui.Monitor(Path(tmp), True)
            w.show()
            try:
                wait()
                self.assertEqual(w.state.level, "normal")
                self.assertEqual(w.plot.key, w.metric_box.currentData())
                w.save()
                for i, mode in enumerate(MODES):
                    w.scenario.setCurrentIndex(i)
                    wait()
                    if mode == "USB lost":
                        self.assertEqual(w.state.level, "lost")
                        self.assertEqual(w.tiles["cell_v"].text(), "—")
                    if mode == "Bypass + failure":
                        w.enter_settings()
                        wait()
                        self.assertFalse(w.edit.allowed)
                        w.edit.reject()
                        wait()
                for i in range(w.tabs.count()):
                    w.tabs.setCurrentIndex(i)
                    self.assertFalse(w.grab().isNull())
                w.enter_settings()
                wait()
                e = w.edit
                self.assertTrue(e.allowed)
                self.assertFalse(e.apply.isEnabled())
                e.value.setCurrentIndex(0)
                e.confirm.setText("APPLY 07")
                e.ack.setChecked(True)
                self.assertTrue(e.apply.isEnabled())
                with patch.object(
                    ui.QMessageBox, "question", return_value=ui.QMessageBox.StandardButton.Yes
                ):
                    e.apply.click()
                    wait()
                self.assertEqual(w.session.demo.beeper, 0)
                self.assertFalse(e.apply.isEnabled())
                e.reject()
                wait()
                w.toggle_monitor()
                wait()
                self.assertIsNone(w.session.link)
                w.toggle_monitor()
                wait()
                self.assertEqual(w.state.level, "normal")
                self.assertEqual(w.plot.key, w.metric_box.currentData())
            finally:
                w.timer.stop()
                if w.pending:
                    w.pending.wait()
                w.stop()
