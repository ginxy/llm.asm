"""Boot the standalone RDNA4 image on Q35/TCG without a passthrough GPU."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile
import time

code = Path(os.environ.get("OVMF_CODE", "/usr/share/OVMF/OVMF_CODE_4M.fd"))
parser = argparse.ArgumentParser()
media = parser.add_mutually_exclusive_group()
media.add_argument("--disk", type=Path)
media.add_argument("--iso", type=Path)
media.add_argument("--vga-fixture", action="store_true")
options = parser.parse_args()
esp = Path("build/amd-rdna4")
drive = f"file=fat:rw:{esp}"
expected = b"No supported AMD Navi 48 display controller"
if options.iso:
    drive = f"media=cdrom,readonly=on,file={options.iso}"
elif options.disk:
    drive = f"snapshot=on,file={options.disk}"
with tempfile.TemporaryDirectory() as tmp:
    if options.vga_fixture:
        # Only in a disposable copy, match QEMU stdvga instead of Navi 48.
        # Exercise GOP handle selection and reject its incompatible PCI BARs
        # before any AMD-specific MMIO. No test IDs in the shipped binary.
        target = Path(tmp) / "esp"
        efi = Path("EFI/BOOT/BOOTX64.EFI")
        image = (esp / efi).read_bytes()
        pci = bytes.fromhex("0210517500000000")
        assert image.count(pci) == 1
        (target / efi).parent.mkdir(parents=True)
        (target / efi).write_bytes(image.replace(pci, bytes.fromhex("3412111100000000")))
        drive = f"file=fat:rw:{target}"
        expected = b"Invalid AMD BAR0/BAR5 resources"
    bios = Path(tmp) / "bios.fd"
    rom = code.read_bytes()
    if len(rom) not in (3653632, 4194304):
        raise ValueError("OVMF_CODE must point to the 4 MiB OVMF build")
    bios.write_bytes(b"\xff" * (4194304 - len(rom)) + rom)
    args = ["qemu-system-x86_64", "-machine", "q35,accel=tcg", "-cpu", "max",
            "-m", "512M", "-bios", str(bios), "-display", "none", "-nic", "none",
            "-serial", "stdio", "-monitor", "none", "-no-reboot",
            "-drive", f"format=raw,{drive}"]
    log = Path("build/rdna4-qemu.log")
    with log.open("wb") as out, subprocess.Popen(args, stdin=subprocess.PIPE, stdout=out,
                                                 stderr=subprocess.STDOUT) as proc:
        def wait_for(marker):
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                transcript = log.read_bytes()
                if marker in transcript:
                    return
                if proc.poll() is not None or b"M0 ERROR" in transcript:
                    break
                time.sleep(0.1)
            raise RuntimeError(f"Missing {marker!r}\n{transcript[-1600:]!r}")

        try:
            wait_for(b"m0> ")
            wait_for(b"ExitBootServices OK / private stack GDT IDT CR3 active")
            wait_for(expected)
            if options.vga_fixture:
                wait_for(b"GOP owner=0000000000000008")
            proc.stdin.write(b"help\n")
            proc.stdin.flush()
            wait_for(b"help memmap pci acpi pat selftest gpu net reboot shutdown")
            proc.stdin.write(b"selftest\n")
            proc.stdin.flush()
            wait_for(b"Ring-0 selftest PASS")
            wait_for(b"CS=0000000000000008")
            print("RDNA4 Q35 boot PASS", drive)
        finally:
            proc.kill()
