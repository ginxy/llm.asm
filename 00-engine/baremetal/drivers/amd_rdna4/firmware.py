"""Build a local R9700 payload. No network access or host driver required."""
import argparse
from hashlib import sha256
from pathlib import Path
import struct
import subprocess
import tempfile

# linux-firmware 0a6871b19abf5d6e024b5d208b101ae53e7fa0de, amdgpu/
# Only these exact images have the component layouts used below.
HASHES = {
    "gc_12_0_1_imu.bin": "b3b301fb636efc77b63ce4d2ced0f90c851d03c19681852faa45598e6f5773fd",
    "gc_12_0_1_me.bin": "56a1ae0031aa938f6b61348a56404ab2cee92f1f45630fc82a801aa4d908f98a",
    "gc_12_0_1_mec.bin": "caf1dbaf72b0ef0c4c973947414033aeec002994f63967bb53e9165195a3c2c3",
    "gc_12_0_1_pfp.bin": "9d8d6188efeca5ef05482d9299c4f102fab7db3dae51a23e59de9baa34997123",
    "gc_12_0_1_rlc.bin": "6ba4459532246a5c415d3cb33c9b1248294e48f67b827e2accb292a8d1a5c0ec",
    "psp_14_0_2_sos.bin": "7b538448b57d4f9dd06b2eea90d4f86a16e65e3027cdecee8db71c2c5f1fa243",
    "sdma_7_0_0.bin": "beaafb53993a106edd392392d5896245ae2a957c6d0f495d0002eec72ad8ad38",
    "sdma_7_0_1.bin": "73c29e1c1714ebc95d2221ba56e187910902891593010653bf9518937e414a59",
    "smu_14_0_2.bin": "1b2054e3f710d1ab8dbdf6ff35914ad376b51caa6337831260c955add874b2ee",
}

# PSP bootloader opcode or LOAD_IP_FW type, file, byte offset, byte count.
# The zero type is LOAD_TOC. RS64 entry for all three engines is 0x7000000003000.
# Layout follows tinygrad AMFirmware (see tinygrad-LICENSE).
COMPONENTS = [
    (0x80000, "psp_14_0_2_sos.bin", 256, 6816),
    (0x10000000, "psp_14_0_2_sos.bin", 420384, 832),
    (0x10000, "psp_14_0_2_sos.bin", 7072, 78272),
    (0xb0000, "psp_14_0_2_sos.bin", 210816, 103792),
    (0xd0000, "psp_14_0_2_sos.bin", 314608, 37280),
    (0xc0000, "psp_14_0_2_sos.bin", 351888, 53344),
    (0x20000, "psp_14_0_2_sos.bin", 85344, 125472),
    (0x0, "psp_14_0_2_sos.bin", 405232, 2304),
    (0x12, "smu_14_0_2.bin", 256, 327168),
    (0x47, "sdma_7_0_0.bin", 256, 47616),
    (0x47, "sdma_7_0_1.bin", 256, 46848),
    (0x57, "gc_12_0_1_pfp.bin", 256, 92512),
    (0x5a, "gc_12_0_1_pfp.bin", 92768, 262144),
    (0x58, "gc_12_0_1_me.bin", 256, 200992),
    (0x5c, "gc_12_0_1_me.bin", 201248, 262144),
    (0x59, "gc_12_0_1_mec.bin", 256, 189152),
    (0x5e, "gc_12_0_1_mec.bin", 189408, 262144),
    (0x44, "gc_12_0_1_imu.bin", 256, 66048),
    (0x45, "gc_12_0_1_imu.bin", 66304, 66048),
    (0x1a, "gc_12_0_1_rlc.bin", 51520, 66048),
    (0x30, "gc_12_0_1_rlc.bin", 117568, 33280),
    (0x8, "gc_12_0_1_rlc.bin", 256, 25088),
]


def kernel(name):
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "smoke.asm"
        source.write_text(f'bits 64\n%include "rdna4.inc"\n%include "{name}_kernel.inc"\n')
        binary = source.with_suffix(".bin")
        subprocess.run(["nasm", "-f", "bin", "-I../kernels/gfx1201/", "-I../kernels/gfx1100/",
                        "-I../kernels/gfx1032/", str(source), "-o", str(binary)], check=True)
        return binary.read_bytes()


def build(directory):
    files = {}
    for name, digest in HASHES.items():
        data = (directory / name).read_bytes()
        if sha256(data).hexdigest() != digest:
            raise ValueError(f"Unexpected firmware SHA-256 for {name}")
        files[name] = data

    # A 4K page per kernel. The native queue reads resource words from its KD.
    image = bytearray()
    for name in ("hello", "rmsnorm"):
        blob = kernel(name)
        if len(blob) > 4096 or struct.unpack_from("<Q", blob, 16)[0] != 256:
            raise ValueError(f"Unexpected kernel layout for {name}")
        image += blob.ljust(4096, b"\0")
    for opcode, name, start, length in COMPONENTS:
        data = files[name][start:start+length]
        if len(data) != length or not 0 < length <= 1 << 20:
            raise ValueError(name)
        sdma = {"sdma_7_0_0.bin": 1, "sdma_7_0_1.bin": 2}.get(name, 0)
        image += struct.pack("<III", opcode, length, sdma) + data
    return image + bytes(12)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_bytes(build(args.directory))
