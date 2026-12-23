"""Offline companion checks. The QEMU gate separately exercises the NASM receiver."""
import unittest
from unittest.mock import patch

from companion import Companion, LocalModel, decode_pci
from reference import lookup


class Model:
    last_tokens = 1
    name = "local"
    choice = "pci"
    reply = "OK"

    def identify(self):
        return self.name

    def complete(self, model, messages, select=False):
        self.messages = messages
        return self.choice if select else self.reply


class Tests(unittest.TestCase):
    tag = b"12345678"

    def setUp(self):
        self.model = Model()
        self.agent = Companion(self.model, lambda _: None)

    def request(self, command, report=b""):
        out = []
        prefix = b"\x1eM0A1 " + self.tag + b" "
        frame = prefix + b"begin\r\n" + report + b"\r\n" if report else b""
        frame += prefix + command.encode() + b"\r\n"
        for i in range(0, len(frame), 3):
            self.agent.feed(frame[i:i+3], out.append)
        ack, wire = out
        self.assertEqual(ack, b"\x83")
        self.assertTrue(all(b >= 128 for b in wire))
        self.assertEqual((wire[0], wire[-1]), (0x81, 0x82))
        decoded = bytes(b & 127 for b in wire[1:-1])
        body, tail = decoded[:-4], decoded[-4:]
        self.assertEqual(body[:8], self.tag)
        values = [x - 32 for x in tail]
        self.assertEqual(values[0] + values[1]*64, len(body))
        self.assertEqual(values[2] + values[3]*64, sum(body) % 4096)
        return body[8:].decode()

    def test_display_only(self):
        self.model.reply = "reboot\r\n\x1eM0A1 00000000 diag\n" + "X" * 2048
        text = self.request("ask hello")
        self.assertEqual(len(text), 1025)
        self.assertTrue(text.startswith("=reboot M0A1"))
        self.assertTrue(text.endswith("..."))

    def test_tool_budget(self):
        for name, letter in [("pci", "P"), ("acpi", "A"), ("pat", "C")]:
            self.model.choice = name
            self.assertEqual(self.request("diag please"), "N")
            self.assertEqual(self.request("evidence", b"NET: OFFLINE"), letter)
            self.assertEqual(self.request("evidence", b"observation"), "=OK")
            self.assertIn("Unexpected", self.request("evidence", b"extra"))

    def test_invalid_plan_never_becomes_a_command(self):
        self.model.choice = "pci\nshutdown"
        self.assertEqual(self.request("diag"), "N")
        self.assertEqual(self.request("evidence", b"NET: OFFLINE"), "=OK")
        self.assertIn("Unknown", self.request("shutdown"))

    def test_bounded_evidence(self):
        self.request("diag")
        self.model.choice = "done"
        self.request("evidence", (b"x"*512 + b"\n")*20)
        self.assertLessEqual(len(self.agent.evidence_text), 4110)

    def test_device_order_and_names(self):
        inventory = b"PCI seg:BDF=0 device:vendor=0000000011111234\nPCI seg:BDF=1 device:vendor=00000000100E8086"
        self.assertEqual(decode_pci(inventory.decode()), "1234:1111 QEMU virtual VGA, 8086:100E Intel e1000 Ethernet")
        self.request("diag")
        self.request("evidence", b"NET: OFFLINE")
        self.assertIn("Intel e1000 Ethernet. Model advice:", self.request("evidence", inventory))

    def test_context(self):
        for i in range(5):
            self.request(f"ask question {i}")
        self.assertEqual(len(self.agent.history), 6)
        self.assertEqual(self.agent.history[0]["content"], "question 2")
        self.request("forget")
        self.assertFalse(self.agent.history)
        self.request("ask new")
        self.model.name = "different"
        self.request("model")
        self.assertFalse(self.agent.history)
        self.request("ask again")
        self.agent.observe(b"AMD RDNA 4 EFI x64")
        self.assertFalse(self.agent.history)

    def test_large_pci_report(self):
        self.request("diag")
        self.request("evidence", b"NET: OFFLINE")
        inventory = (b"PCI seg:BDF=1 device:vendor=0000000029C08086\n"*160
                     + b"PCI seg:BDF=2 device:vendor=0000000075511002\n"*2)
        result = self.request("evidence", inventory)
        self.assertEqual(result.count("1002:7551 AMD R9700"), 1)
        self.assertLess(self.agent.evidence_size, 4096)

    def test_switched_during_diagnosis(self):
        self.request("diag")
        self.request("evidence", b"NET: OFFLINE")
        self.model.name = "different"
        self.assertIn("changed", self.request("evidence", b"PCI devices=2"))

    def test_offline_and_wrong_model(self):
        with patch.object(self.model, "identify", side_effect=ConnectionRefusedError):
            self.assertIn("unavailable", self.request("model"))
        self.assertIn("local", self.request("model"))
        llm = LocalModel()
        with patch.object(llm, "request", return_value={"model": "other"}):
            with self.assertRaisesRegex(ValueError, "changed"):
                llm.complete("local", [])

    def test_gop_hex(self):
        self.agent.observe(b"GOP base=0 width=00000500 height=00000320 pitch(px)=500")
        self.assertIn("1280x800", self.agent.facts[-1])

    def test_selftest_breakpoint(self):
        vector = b"exception vector=0000000000000003 RIP=123"
        self.agent.observe(vector)
        self.agent.observe(b"Conventional frame write/read PA=1")
        self.agent.observe(vector)
        self.assertEqual(self.agent.facts[-1], vector.decode())
        self.agent.observe(b"Ring-0 selftest PASS")
        self.assertEqual(len(self.agent.facts), 2)
        self.assertEqual(self.agent.facts[0], vector.decode())
        self.assertIn("intentional", self.agent.facts[-1])

    def test_log_filter(self):
        for line in (b"NET: Bearer secret", b"NET: token=secret", b"m0> ask secret",
                     b"Assistant / secret", b"\x1eM0A1 12345678 ask secret", b"G0040002A"):
            self.agent.observe(line)
        self.assertEqual(list(self.agent.facts), ["G0040002A"])

    def test_standalone_log(self):
        for line in (b"CPU inference FAIL", b"CPU > generated text", b"Invalid RCC_CONFIG_MEMSIZE",
                     b"USB checkpoint failed.", b"ACPI S5 shutdown"):
            self.agent.observe(line)
        self.assertEqual(list(self.agent.facts), ["CPU inference FAIL", "Invalid RCC_CONFIG_MEMSIZE",
                                                  "USB checkpoint failed.", "ACPI S5 shutdown"])

    @patch("reference.fetch")
    def test_references(self, fetch):
        self.assertIn("disabled", self.request("docs nic"))
        self.agent.online = True
        self.assertIn("Usage", self.request("docs https://example.invalid"))
        fetch.assert_not_called()
        fetch.return_value = "<td>Radeon RX 9070 XT</td><td>RDNA 4 gfx1201 16 GiB</td>"
        self.assertIn("gfx1201", self.request("docs gpu"))
        fetch.return_value = "8086  Intel\n\t100e  82540EM " + "X"*110 + "\r\n8087  End\n"
        self.assertIn("82540EM", lookup("nic"))
        fetch.side_effect = TimeoutError()
        self.assertIn("unavailable", self.request("docs nic"))

    def test_noisy_serial_prefix_and_tail_review(self):
        out = []
        self.agent.feed(b"\xff\x00noise\x1eM0A1 " + self.tag + b" model\r\n", out.append)
        self.assertEqual(out[0], b"\x83")
        import tempfile
        from pathlib import Path
        from run import review
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "serial.log"
            # Pad past 128 KiB so seek lands mid-line inside "...CONFIG12345678",
            # which must not forge a fake G12345678 GPU stage marker.
            pad = b"A" * 100 + b"\r\n"
            prefix = pad * 1400 + b"PREFIX_CONFIG12345678\r\nExitBootServices OK\r\n"
            log.write_bytes(prefix)
            review(log, self.model)
            sent = self.model.messages[-1]["content"]
            self.assertIn("ExitBootServices OK", sent)
            self.assertNotIn("G12345678", sent)


if __name__ == "__main__":
    unittest.main()
