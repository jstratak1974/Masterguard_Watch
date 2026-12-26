import unittest
from unittest.mock import patch, Mock
from bridge import PhoenixtecLink, devices, key, ENDPOINT


class USBTimeoutError(Exception):
    pass


class FakeUSB:
    def __init__(self, reply=()):
        self.reply = list(reply)
        self.writes = []
        self.reads = []
        self.sent = False
        self.bus = 1
        self.address = 4

    def ctrl_transfer(self, *args, **kwargs):
        self.writes.append((args, kwargs))
        self.sent = True
        return len(args[4])

    def read(self, ep, n, timeout):
        self.reads.append((ep, n, timeout))
        if not self.sent or not self.reply:
            raise USBTimeoutError()
        v = self.reply.pop(0)
        if isinstance(v, Exception):
            raise v
        return v


class USBTests(unittest.TestCase):
    def link(self, reply=()):
        l = PhoenixtecLink()
        l.dev = FakeUSB(reply)
        return l

    def test_wire_and_fragmented_reply(self):
        l = self.link([b"(00,1", b"00 0017\r"])
        self.assertEqual(l.query("GBS", "00"), "(00,100 0017")
        self.assertEqual(l.dev.writes[0][0], (0x42, 0x0D, 0, 0, b"GBS,00\r"))
        self.assertTrue(all(x[0] == ENDPOINT for x in l.dev.reads))

    def test_echo_then_reply(self):
        l = self.link([b"Q3\r(230.0\r"])
        self.assertEqual(l.query("Q3", "00"), "(230.0")

    def test_timeout_and_no_repeat(self):
        l = self.link([b"partial", USBTimeoutError()])
        with self.assertRaisesRegex(RuntimeError, "No reply"):
            l.query("Q3", "00")
        self.assertTrue(l.uncertain)
        self.assertEqual(len(l.dev.writes), 1)
        with self.assertRaisesRegex(RuntimeError, "No write"):
            l.send_setting("SS---0,07")
        self.assertEqual(len(l.dev.writes), 1)

    def test_short_write(self):
        l = self.link()
        l.dev.ctrl_transfer = Mock(return_value=1)
        with self.assertRaisesRegex(RuntimeError, "Incomplete USB write"):
            l.query("Q3", "00")
        self.assertEqual(l.dev.ctrl_transfer.call_count, 1)

    def test_allowlist(self):
        l = self.link()
        with self.assertRaises(ValueError):
            l.query("S.0", "00")
        self.assertEqual(l.dev.writes, [])

    def test_enumeration(self):
        with patch("bridge.candidates", return_value=[FakeUSB()]):
            self.assertEqual(devices(), [("06DA:0002 | bus 1, address 4", (1, 4))])

    def test_whitelist(self):
        l = self.link()
        for bad in ["SS0001,07", "FCLR,07", "SS--3-,07", "SS---1,07\rS", "SS---1,07\n"]:
            with self.assertRaises(ValueError):
                l.send_setting(bad)
        self.assertEqual(l.dev.writes, [])
        l.send_setting("SS---1,07")
        self.assertEqual(len(l.dev.writes), 1)

    def test_mismatch(self):
        d = FakeUSB()
        d.iManufacturer = 1
        d.iProduct = 2
        with patch("bridge.candidates", return_value=[d]), patch(
            "usb.util.get_string", return_value="Another bridge"
        ), patch("usb.util.dispose_resources"):
            with self.assertRaisesRegex(Exception, "Unsupported USB"):
                PhoenixtecLink().open(key(d), 1)
        self.assertFalse(d.writes)
