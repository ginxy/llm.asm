"""Build in isolation and keep a known-good ISO if a QEMU gate fails."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from run import ROOT, BUILD, run_vm, Fixture


def build():
    BUILD.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        stage = Path(tmp)
        efi = stage / "BOOTX64.EFI"
        iso = stage / "console.iso"
        subprocess.run(["nasm", "-Wall", "-Werror", "-w-reloc-abs-dword", "-w-reloc-abs-qword",
                        "-DGPU_TARGET_GFX1201", "-DRDNA_AGENT", "-f", "bin", "loader.asm",
                        "-o", str(efi)], check=True, cwd=ROOT)
        subprocess.run([sys.executable, "drivers/amd_rdna4/media.py", str(efi), str(iso), "--iso"],
                       check=True, cwd=ROOT)
        for ethernet in (True, False):
            run_vm(iso, Fixture(), test=True, ethernet=ethernet)
        digest = lambda file: sha256(file.read_bytes()).hexdigest()
        manifest = stage / "verified.json"
        manifest.write_text(json.dumps({"efi": digest(efi), "iso": digest(iso)}, indent=2) + "\n")
        current = BUILD / "console.iso"
        old = BUILD / "verified.json"
        if current.exists() and old.exists() and digest(current) == json.loads(old.read_text())["iso"]:
            shutil.copyfile(current, stage / "previous.iso")
            (stage / "previous.iso").replace(BUILD / "previous.iso")
        target = BUILD / "EFI" / "BOOT" / efi.name
        target.parent.mkdir(parents=True, exist_ok=True)
        efi.replace(target)
        iso.replace(current)
        manifest.replace(old)
        print("Verified agent ISO", current)


if __name__ == "__main__":
    build()
