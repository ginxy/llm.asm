"""Exercise strict recovery, partial recordings and the operator's summary."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest

from recover import checked_prefix, decode, inspect

NAME = "M0123456.LOG"


def recording(text):
    body = text.ljust(256*480, b" ")
    return b"".join(f"M0123456:0123456789ABCDEF:{i:02X}\r\n".encode()
                    + body[i*480:(i+1)*480] + b"\r\n" for i in range(256))


class Recovery(unittest.TestCase):
    def test_short_last_sector(self):
        raw = recording(b"CPU inference PASS")
        self.assertEqual(decode(NAME, raw), b"CPU inference PASS")
        for short in (raw[:-482], raw[:-1], raw[:-512]):
            with self.assertRaises(ValueError):
                decode(NAME, short)
            self.assertEqual(checked_prefix(NAME, short), (b"CPU inference PASS", 255))

    def test_inconsistent_stamp(self):
        raw = bytearray(recording(b"a"*480 + b"never include this"))
        raw[512+9] = ord("F")
        self.assertEqual(checked_prefix(NAME, raw), (b"a"*480, 1))
        with self.assertRaises(ValueError):
            decode(NAME, raw)

    def test_partial_export_and_summary(self):
        failures = (b"AMD PCI memory decoding disabled", b"Invalid AMD BAR0/BAR5 resources",
                    b"Invalid RCC_CONFIG_MEMSIZE", b"Full VRAM aperture required for discovery. Enable ReBAR.",
                    b"Invalid AMD IP discovery table", b"Expected GC 12.0.1", b"AMD VRAM pixel readback failed")
        text = b"\r\n".join((*failures, b"m0> ask ACPI S5 shutdown", b"ExitBootServices OK"))
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(StringIO()) as log:
            path = Path(folder) / NAME
            path.write_bytes(recording(text)[:1024])
            with self.assertRaises(ValueError):
                inspect(path, path.parent)
            inspect(path, path.parent, salvage=True)
            self.assertTrue(path.with_suffix(".partial.txt").is_file())
            self.assertFalse(path.with_suffix(".txt").exists())
            self.assertIn("PARTIAL", log.getvalue())
            self.assertIn("No shutdown marker", log.getvalue())
            for line in failures:
                self.assertIn(line.decode(), log.getvalue())


if __name__ == "__main__":
    unittest.main()
