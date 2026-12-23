"""Common Q35/OVMF setup for the RDNA console and test images."""
import os
from pathlib import Path


def qemu_args(tmp, drive, interactive=False, capture=False, ethernet=False):
    code = Path(os.environ.get("OVMF_CODE", "/usr/share/OVMF/OVMF_CODE_4M.fd"))
    bios = Path(tmp) / "bios.fd"
    rom = code.read_bytes()
    if len(rom) not in (3653632, 4194304):
        raise ValueError("OVMF_CODE must point to the 4 MiB OVMF build")
    bios.write_bytes(b"\xff" * (4194304 - len(rom)) + rom)
    # With PS/2 disabled, successful typing proves the xHCI path works.
    machine = "q35,accel=tcg" + (",i8042=off" if capture else "")
    network = (["-netdev", "user,id=lab,restrict=on", "-device", "e1000,netdev=lab,romfile="]
               if ethernet else ["-nic", "none"])
    args = ["qemu-system-x86_64", "-machine", machine, "-cpu", "max",
            "-m", "512M", "-bios", str(bios), *network,
            "-device", "qemu-xhci", "-device", "usb-kbd",
            "-monitor", "none",
            "-drive", f"format=raw,{drive}"]
    if interactive and os.name == "nt":
        args += ["-display", "sdl,gl=off"]
    return args
