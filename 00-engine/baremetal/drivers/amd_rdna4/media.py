"""Package the standalone EFI as a FAT removable disk or UEFI El Torito ISO."""
import argparse
from pathlib import Path
import tempfile

from pyfatfs.PyFat import PyFat
from pyfatfs.PyFatFS import PyFatFS


def package(efi, output, optical):
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        disk = Path(tmp) / "esp.img"
        disk.touch()
        fat = PyFat()
        fat.mkfs(str(disk), PyFat.FAT_TYPE_FAT16, size=16 << 20, label="LLMASM")
        fat.close()
        with PyFatFS(str(disk)) as fs:
            fs.makedirs("EFI/BOOT")
            fs.writebytes("EFI/BOOT/BOOTX64.EFI", efi.read_bytes())
        if not optical:
            disk.replace(output)
            return

        import pycdlib

        iso = pycdlib.PyCdlib()
        iso.new(vol_ident="LLMASM")
        iso.add_file(str(disk), iso_path="/ESP.IMG;1")
        iso.add_eltorito("/ESP.IMG;1", platform_id=0xEF, efi=True)
        iso.write(str(output))
        iso.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("efi", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--iso", action="store_true")
    args = parser.parse_args()
    package(args.efi, args.output, args.iso)
