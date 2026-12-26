import unittest, tempfile
from pathlib import Path
from unittest.mock import patch, Mock
from watch import Session, State, DEFAULTS, MODES, Journal
from engine import Demo, plan
from protocol import READ, parse


class Monitoring(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name)
        self.s = Session(self.path, True)
        self.d = self.s.demo
        self.d.send_setting = Mock(wraps=self.d.send_setting)
        self.d.query = Mock(wraps=self.d.query)

    def test_no_monitor_writes(self):
        for action in ["poll", "refresh", "details", "pause", "poll", "inspect"]:
            self.s.run(action)
        self.assertTrue(all(c.args[0] in READ for c in self.d.query.call_args_list))
        self.d.send_setting.assert_not_called()
        self.assertFalse(self.s.editor.ticket)

    def test_events(self):
        state = State()
        pay = self.s.run("poll")
        self.assertEqual(pay["hw"]["address"], "07")
        self.assertEqual(pay["live"]["pack_v"], round(18 * pay["live"]["cell_v"], 2))
        state.update(pay, DEFAULTS)
        self.assertEqual(state.level, "normal")
        self.assertFalse(state.update(pay, DEFAULTS))
        problem = self.s.run("mode", "Bypass + failure")
        state.update(problem, DEFAULTS)
        self.assertEqual(state.level, "critical")
        self.assertIn("Bypass", state.message)
        self.assertFalse(state.update(problem, DEFAULTS))
        self.assertEqual(state.update(self.s.run("mode", "Normal"), DEFAULTS)[0][0], "Recovered")

    def test_usb_loss(self):
        self.s.run("poll")
        with self.assertRaises(RuntimeError):
            self.s.run("mode", "USB lost")
        self.assertIsNone(self.s.link)
        self.assertIn("live", self.s.run("mode", "Normal"))

    def test_modes_lock(self):
        for mode in MODES:
            if mode in ("USB lost", "Maintenance"):
                continue
            self.s.run("mode", mode)
            self.assertTrue(self.s.run("inspect")[1])
        self.d.send_setting.assert_not_called()

    def review(self):
        self.s.run("mode", "Maintenance")
        snap, why = self.s.run("inspect")
        self.assertFalse(why)
        return snap

    def test_change_serial(self):
        snap = self.review()
        old = self.d.query._mock_wraps
        self.d.query.side_effect = lambda *a: old(*a).replace("DEMO-A1000", "OTHER")
        with self.assertRaises(ValueError):
            self.s.run("apply", (snap, "beeper", 0, "APPLY 07", True))
        self.d.send_setting.assert_not_called()

    def test_change_status(self):
        snap = self.review()
        self.d.mode = "Bypass + failure"
        with self.assertRaises(ValueError):
            self.s.run("apply", (snap, "beeper", 0, "APPLY 07", True))
        self.d.send_setting.assert_not_called()

    def test_one_use(self):
        for token, ack in [("APPLY 00", True), ("APPLY 07", False)]:
            s = self.review()
            with self.assertRaises(ValueError):
                self.s.run("apply", (s, "beeper", 0, token, ack))
            with self.assertRaises(RuntimeError):
                self.s.run("apply", (s, "beeper", 0, "APPLY 07", True))
        self.d.send_setting.assert_not_called()

    @patch("engine.time.sleep")
    def test_verification(self, _):
        for k, value, wire in [
            ("beeper", 0, "SS---0,07"),
            ("packs", 1, "SS--1-,07"),
            ("id", 12, "SS12--,07"),
        ]:
            s = self.review()
            new = self.s.run("apply", (s, k, value, "APPLY 07", True))
            self.assertEqual(getattr(new, k), value)
            self.assertEqual(self.d.send_setting.call_args.args, (wire,))
            self.assertIsNone(self.s.link)
        self.assertEqual(self.s.run("poll")["hw"]["address"], "12")
        self.assertEqual(len((self.path / "changes.jsonl").read_text().splitlines()), 6)

    @patch("engine.time.sleep")
    def test_no_retry(self, _):
        self.d.send_setting.side_effect = lambda x: None
        s = self.review()
        with self.assertRaisesRegex(RuntimeError, "UNKNOWN"):
            self.s.run("apply", (s, "beeper", 0, "APPLY 07", True))
        self.assertTrue(self.s.editor.blocked)
        self.assertTrue(self.s.run("inspect")[1])
        self.d.send_setting.assert_called_once()

    def test_no_arbitrary_writes(self):
        s = self.review()
        for key, val in [
            ("id", 100),
            ("packs", 3),
            ("id", True),
            ("packs", 0),
            ("cells", 12),
            ("raw", 0),
        ]:
            with self.assertRaises(ValueError):
                plan(s, key, val)

    def test_invalid_reply(self):
        for msg in ["(07,08 0 1", "(07,07 0 0more", "(07,07 0 2", "(06,07 0 1"]:
            with self.assertRaises(ValueError):
                parse("GS", msg, "07")

    def test_retention(self):
        old = self.path / "samples-2000-01-01.csv"
        old.touch()
        j = Journal(self.path)
        j.append("events", ["now", "alert", "USB lost"], 30)
        self.assertFalse(old.exists())
        self.assertEqual(j.recent(), [["now", "alert", "USB lost"]])

    def test_bad_wh_raw_export(self):
        self.d.query.side_effect = lambda *a: "(unknown firmware"
        report = self.s.run("details")
        self.assertIn("error", report)
        self.assertEqual(report["WH"], "(unknown firmware")
        self.d.query.assert_called_once()
        self.d.send_setting.assert_not_called()
        self.assertIsNone(self.s.link)

    def test_review_expiry(self):
        first = self.review()
        with patch("engine.time.monotonic", return_value=self.s.editor.ticket[1] + 76):
            with self.assertRaises(ValueError):
                self.s.run("apply", (first, "beeper", 0, "APPLY 07", True))
        self.d.send_setting.assert_not_called()

    def test_suspend_after_cable_loss(self):
        old = self.review()
        self.s.run("pause")
        with self.assertRaises(RuntimeError):
            self.s.run("apply", (old, "beeper", 0, "APPLY 07", True))
        self.d.send_setting.assert_not_called()

    def test_battery_flags(self):
        from engine import condition

        frame = self.d.query("Q3", "07")
        q = parse("Q3", frame[:-8] + "00011000", "07")
        level, reason = condition(q)
        self.assertEqual(level, "critical")
        self.assertTrue(q["battery_disconnected"])
        self.assertTrue(q["replace_battery"])
