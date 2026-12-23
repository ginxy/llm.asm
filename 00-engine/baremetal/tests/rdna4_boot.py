"""Boot the standalone RDNA4 image on Q35/TCG without a passthrough GPU."""
import argparse
import json
import os
import shutil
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
parser.add_argument("--compute", action="store_true", help="Check the no-GPU compute guard")
parser.add_argument("--host-hip", action="store_true", help="Run fixed R9700 tests through Windows HIP")
parser.add_argument("--model-test", action="store_true", help="Include a local model inference request")
mode = parser.add_mutually_exclusive_group()
mode.add_argument("--capture", action="store_true",
                  help="Test via emulated USB only and capture boot and self-test screenshots")
mode.add_argument("--interactive", action="store_true",
                  help="Open the graphical console with a USB keyboard and wait for shutdown")
options = parser.parse_args()
if (options.interactive or options.capture) and options.vga_fixture:
    parser.error("the VGA fixture is for automated testing only")
if options.model_test and (not options.host_hip or options.interactive):
    parser.error("--model-test requires the automated --host-hip mode")
if options.host_hip:
    if options.capture or options.compute or options.iso or options.disk or options.vga_fixture:
        parser.error("--host-hip uses its own QEMU-only ISO and serial connection")
    options.iso = Path("build/llm-asm-r9700-hip.iso")
esp = Path("build/amd-rdna4")
drive = f"file=fat:rw:{esp}"
expected = b"No supported AMD Navi 48 display controller"
if options.iso:
    drive = f"media=cdrom,readonly=on,file={options.iso}"
elif options.disk:
    drive = f"snapshot=on,file={options.disk}"
with tempfile.TemporaryDirectory() as tmp:
    if options.interactive and options.iso:
        # Keep the running VM independent of later builds on Windows.
        private_iso = Path(tmp) / "boot.iso"
        shutil.copyfile(options.iso, private_iso)
        drive = f"media=cdrom,readonly=on,file={private_iso}"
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
    # With PS/2 disabled, successful typing proves the xHCI path works.
    machine = "q35,accel=tcg" + (",i8042=off" if options.capture else "")
    args = ["qemu-system-x86_64", "-machine", machine, "-cpu", "max",
            "-m", "512M", "-bios", str(bios), "-nic", "none",
            "-device", "qemu-xhci", "-device", "usb-kbd",
            "-monitor", "none",
            "-drive", f"format=raw,{drive}"]
    if options.interactive and os.name == "nt":
        args += ["-display", "sdl,gl=off"]
    if options.host_hip:
        from rdna4_host import run_vm
        run_vm(args + ["-name", "R9700 - Windows host tests"], options.interactive, options.model_test)
        raise SystemExit
    if options.interactive:
        log = Path("build/rdna4-qemu.log")
        subprocess.run(args + ["-serial", f"file:{log}"], check=True)
        raise SystemExit
    log = Path("build/rdna4-test.log")
    if options.capture:
        args.extend(["-display", "none", "-serial", f"file:{log}", "-qmp", "stdio"])
        output = Path(tmp) / "qmp.log"
        log.write_bytes(b"")
    else:
        args.extend(["-display", "none", "-serial", "stdio", "-no-reboot"])
        output = log
    with output.open("wb") as out, subprocess.Popen(args, stdin=subprocess.PIPE, stdout=out,
                                                    stderr=subprocess.STDOUT) as proc:
        def qmp(command, **params):
            request = {"execute": command, "arguments": params}
            proc.stdin.write(json.dumps(request).encode() + b"\n")
            proc.stdin.flush()

        def type_line(line):
            if options.capture:
                for key in [*line, "ret"]:
                    qmp("send-key", keys=[{"type": "qcode", "data": key}], **{"hold-time": 55})
                    time.sleep(0.14)
            else:
                proc.stdin.write(line.encode() + b"\n")
                proc.stdin.flush()

        def capture(name):
            path = Path(tmp) / name
            time.sleep(0.3)  # allow the emulated VGA to refresh
            qmp("screendump", filename=str(path), format="png")
            for _ in range(50):
                if path.exists() and path.read_bytes().endswith(b"IEND\xaeB\x60\x82"):
                    (log.parent / name).write_bytes(path.read_bytes())
                    return
                time.sleep(0.1)
            raise RuntimeError(output.read_text(errors="replace")[-1000:])

        def wait_for(marker, start=0, timeout=45):
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                transcript = log.read_bytes()[start:]
                if marker in transcript:
                    return
                if proc.poll() is not None or b"M0 ERROR" in transcript:
                    break
                time.sleep(0.1)
            raise RuntimeError(f"Missing {marker!r}\n{transcript[-1600:]!r}")

        try:
            wait_for(b"m0> ")
            wait_for(b"ExitBootServices OK / private stack GDT IDT CR3 active")
            wait_for(b"USB: xHCI HID input ready")
            wait_for(expected)
            if options.vga_fixture:
                wait_for(b"GOP owner=0000000000000008")
            if options.capture:
                qmp("qmp_capabilities")
                capture("rdna4-boot.png")
            type_line("help")
            wait_for(b"m0> help\r\nhelp memmap pci acpi pat selftest gpu net reboot shutdown")
            if options.compute:
                for command in ("preflight", "compute"):
                    offset = log.stat().st_size
                    type_line(command)
                    wait_for(b"Compute unavailable. Requires a cold R9700 with full ReBAR.", offset)
            type_line("selftest")
            wait_for(b"Ring-0 selftest PASS")
            wait_for(b"CS=0000000000000008")
            if options.capture:
                capture("rdna4-test.png")
                # A reset must reach a fresh shell even without an i8042.
                offset = log.stat().st_size
                type_line("reboot")
                wait_for(b"UEFI cold reset", offset)
                wait_for(b"AMD RDNA 4 EFI x64", offset)
                wait_for(b"ExitBootServices OK / private stack GDT IDT CR3 active", offset)
                wait_for(b"USB: xHCI HID input ready", offset)
                wait_for(b"m0> ", offset)
                type_line("shutdown")
                wait_for(b"ACPI S5 shutdown", offset)
                if proc.wait(timeout=10):
                    raise RuntimeError("QEMU shutdown failed")
            print("RDNA4 Q35 boot PASS", drive)
        finally:
            proc.kill()
