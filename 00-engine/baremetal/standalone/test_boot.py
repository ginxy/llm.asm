"""End-to-end disposable USB boots. No physical drives or model server."""
import argparse
import json
import re
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time

from pyfatfs.PyFat import PyFat
from pyfatfs.PyFatFS import PyFatFS

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from rdna4_vm import qemu_args
from train import EXAMPLES
from recover import checked_prefix, decode

OUT = ROOT / "build" / "standalone"
OFFSET = 2048 * 512


def make_disk(disk, efi, enabled):
    part = disk.with_suffix(".fat")
    part.touch()
    fat = PyFat()
    fat.mkfs(str(part), PyFat.FAT_TYPE_FAT32, size=64 << 20, label="DIAG")
    fat.close()
    with PyFatFS(str(part)) as fs:
        fs.makedirs("EFI/BOOT")
        fs.writebytes("EFI/BOOT/BOOTX64.EFI", efi)
        if enabled:
            fs.writebytes("M0LOG.ON", b"M0TRACE1")
        fs.writebytes("GUIDE.TXT", b"First pass: log, ask boot, infer, shutdown.\r\n")
        fs.writebytes("KEEP.TXT", b"unrelated user data")
    mbr = bytearray(OFFSET)
    mbr[450] = 12
    struct.pack_into("<II", mbr, 454, 2048, part.stat().st_size // 512)
    mbr[510:512] = b"\x55\xaa"
    with disk.open("wb") as dst:
        dst.write(mbr)
        dst.write(part.read_bytes())


REFUSAL = b"Compute unavailable. Requires a cold R9700 with full ReBAR."


def check_preflight(output, r9700):
    assert (REFUSAL in output) == r9700
    assert (b"preflight compute" in output) == r9700
    assert b"Experimental R9700 cold start" not in output
    assert not re.search(rb"(?m)^G[0-9A-F]{8}\r?$", output)


def boot(disk, enabled=True, corrupt=False, r9700=False):
    drive = f"if=none,id=stick,file={disk}"
    args = qemu_args(disk.parent, drive)
    args += ["-device", "usb-storage,drive=stick,bootindex=1", "-display", "none",
             "-serial", "stdio", "-no-reboot"]
    transcript = OUT / "last-boot.log"
    with transcript.open("wb", buffering=0) as output, subprocess.Popen(
            args, stdin=subprocess.PIPE, stdout=output) as vm:
        def wait(marker, offset=0):
            deadline = time.monotonic() + 40
            while time.monotonic() < deadline and vm.poll() is None:
                data = transcript.read_bytes()[offset:]
                if marker in data:
                    return data
                time.sleep(.05)
            raise RuntimeError(f"Missing {marker!r}. See {transcript}")

        def command(text, expected):
            offset = transcript.stat().st_size
            for ch in text.encode() + b"\n":
                vm.stdin.write(bytes([ch]))
                vm.stdin.flush()
                time.sleep(.012)
            data = wait(b"m0> ", offset)
            assert expected in data, data

        try:
            first = wait(b"m0> ")
            check_preflight(first, r9700)
            for marker in (b"ExitBootServices OK", b"Ring-0 selftest PASS", b"CPU inference PASS",
                           b"USB checkpoints active" if enabled else b"RAM only"):
                assert marker in first, first[-1200:]
            if corrupt:
                # Damage the next sector of this disposable VM disk. The
                # driver must leave it alone, and earlier text must survive.
                image = disk.read_bytes()
                name = first.split(b"Log / ")[1][:8]
                stamps = [i for i in range(0, len(image), 512) if image.startswith(name+b":", i)]
                assert len(stamps) == 256
                stamps.sort(key=lambda i: int(image[i+26:i+28], 16))
                raw = b"".join(image[i:i+512] for i in stamps)
                filename = name.decode() + ".LOG"
                length = len(decode(filename, raw))
                damaged = (length+2)//480
                with disk.open("r+b", buffering=0) as f:
                    f.seek(stamps[damaged])
                    f.write(b"!")
                command("infer", b"USB checkpoint failed")
                command("log", b"USB checkpoint failed")
                vm.stdin.write(b"shutdown\n")
                vm.stdin.flush()
                assert vm.wait(timeout=15) == 0
                after = disk.read_bytes()
                assert after[stamps[damaged]] == 33
                prefix, bad = checked_prefix(filename, b"".join(after[i:i+512] for i in stamps))
                assert bad == damaged and b"CPU inference PASS" in prefix
                return
            command("preflight", REFUSAL if r9700 else b"Unknown command")
            for words, line in EXAMPLES:
                command("ask " + words.split()[0].upper() + "?", line.encode())
            command("ask xyz", b"Unknown topic")
            command("ls", b"GUIDE.TXT")
            command("cat guide.txt", b"First pass: log, ask boot, infer, shutdown.")
            command("clear", b"clear\r\nm0> ")
            command("infer", b"CPU inference PASS")
            command("log", b"USB checkpoints active" if enabled else b"RAM only")
            vm.stdin.write(b"shutdown\n")
            vm.stdin.flush()
            assert vm.wait(timeout=15) == 0
        finally:
            if vm.poll() is None:
                vm.kill()


def keyboard_reboot(disk, old_name, old_raw):
    # Second boot of the same disk. Disable PS/2 and use QMP for real HID
    # input while storage transfers share the xHCI event ring.
    drive = f"if=none,id=stick,file={disk}"
    args = qemu_args(disk.parent, drive, capture=True)
    log = disk.parent / "keyboard.log"
    args += ["-device", "usb-storage,drive=stick,bootindex=1", "-display", "none",
             "-serial", f"file:{log}", "-qmp", "stdio", "-no-reboot"]
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL) as vm:
        def qmp(command, **args):
            vm.stdin.write(json.dumps({"execute": command, "arguments": args}).encode() + b"\n")
            vm.stdin.flush()

        def wait(marker, offset=0):
            for _ in range(400):
                if log.exists() and marker in log.read_bytes()[offset:]:
                    return
                time.sleep(.1)
            raise RuntimeError(f"USB keyboard test missing {marker!r}")

        try:
            wait(b"m0> ")
            qmp("qmp_capabilities")
            time.sleep(.8)  # allow the first pending HID release report to drain
            for text in ("ask boot", "log", "shutdown"):
                offset = log.stat().st_size
                for key in [*text, "ret"]:
                    qmp("send-key", keys=[{"type": "qcode", "data": "spc" if key == " " else key}],
                        **{"hold-time": 85})
                    time.sleep(.20)
                if text != "shutdown":
                    wait(b"m0> ", offset)
            assert vm.wait(timeout=15) == 0
        finally:
            if vm.poll() is None:
                vm.kill()
    with PyFatFS(str(disk), offset=OFFSET, read_only=True) as fs:
        assert fs.readbytes(old_name) == old_raw
        new, = [p for p in fs.listdir("/") if p.endswith(".LOG") and p != old_name]
        text = decode(new, fs.readbytes(new))
        assert b"m0> ask boot" in text and b"CPU > UEFI started" in text, text[-620:]
        assert b"ACPI S5 shutdown" in text
    print("USB keyboard and previous log retained PASS", flush=True)


def test(efi, enabled, r9700):
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        disk = Path(tmp) / "stick.img"
        make_disk(disk, efi, enabled)
        boot(disk, enabled, r9700=r9700)
        with PyFatFS(str(disk), offset=OFFSET, read_only=True) as fs:
            assert fs.readbytes("KEEP.TXT") == b"unrelated user data"
            assert fs.readbytes("EFI/BOOT/BOOTX64.EFI") == efi
            logs = [p for p in fs.listdir("/") if p.endswith(".LOG")]
            assert len(logs) == int(enabled), logs
            if enabled:
                raw = fs.readbytes(logs[0])
                assert len(raw) == 131072
                trace = decode(logs[0], raw)
                check_preflight(trace.split(b"m0> ", 1)[0], r9700)
                (OUT / logs[0]).write_bytes(raw)
                (OUT / "recovered.txt").write_bytes(trace.rstrip())
                for marker in (b"before PCI discovery", b"ExitBootServices OK", b"CPU inference PASS",
                               b"ask xyz", b"ACPI S5 shutdown"):
                    assert marker in trace, marker
        if enabled:
            keyboard_reboot(disk, logs[0], raw)
    print("USB trace" if enabled else "No marker", "PASS", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("efi", type=Path)
    parser.add_argument("--r9700", action="store_true", help="Require boot and shell preflight refusal on QEMU")
    options = parser.parse_args()
    image = options.efi.read_bytes()
    test(image, True, options.r9700)
    test(image, False, options.r9700)
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        disk = Path(tmp) / "fault.img"
        make_disk(disk, image, True)
        boot(disk, corrupt=True, r9700=options.r9700)
    print("Changed sectors rejected PASS")
