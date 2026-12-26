import unittest
from protocol import parse, command


class ProtocolTests(unittest.TestCase):
    def test_wh(self):
        s = "(00 10.06 03.09 A  700  + 0 Bat Pack-19        0 230 50.00 012 02.30 006.00 012.00 018 10 40 160 276 47.00 53.00"
        d = parse("WH", s)
        self.assertEqual(d["cells"], 12)
        self.assertEqual(d["model"], "A700-19")
        self.assertEqual(d["configured_cell_v"], 2.3)

    def test_q3(self):
        d = parse("Q3", "(00 225.9 225.9 229.3 043 50.0 02.27 23.4 017.03 100 00000000 00000000")
        self.assertEqual(d["runtime_s"], 1023)
        self.assertEqual(d["cell_v"], 2.27)
        self.assertFalse(d["bypass"])

    def test_fault(self):
        d = parse("FLT", "(00,7 0043 0000:16:48:06 " + " ".join(["0 0000 0000:00:00:00"] * 4))
        self.assertEqual(d[0]["description"], "Inverter output short circuit")
        self.assertEqual(len(d), 5)

    def test_battery(self):
        self.assertEqual(parse("GBS", "(00,100 0017 0000 0708 0712 0994 115 02.28")["cell_v"], 2.28)

    def test_wrong_address(self):
        with self.assertRaises(ValueError):
            parse("GBS", "(01,100 0017 0000 0708 0712 0994 115 02.28")

    def test_invalid(self):
        for s in [
            "NAK",
            "(00 1 2",
            "(00 225.9 225.9 229.3 043 50.0 nan 23.4 017.03 100 00000000 00000000",
        ]:
            with self.assertRaises(ValueError):
                parse("Q3", s)
        with self.assertRaises(ValueError):
            command("S.0")
        self.assertEqual(command("FLT", "01"), "FLT,01")


if __name__ == "__main__":
    unittest.main()
