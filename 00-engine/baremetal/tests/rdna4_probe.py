"""Run the native NASM probe against sparse, read-only PCI/MMIO/VRAM fixtures."""
from pathlib import Path
from struct import pack, pack_into, unpack, unpack_from
import subprocess
import tempfile

from unicorn import Uc, UC_ARCH_X86, UC_MODE_64, UC_PROT_READ
from unicorn.x86_const import (UC_X86_REG_RAX, UC_X86_REG_RDI, UC_X86_REG_RDX,
                               UC_X86_REG_RSI, UC_X86_REG_RSP, UC_X86_REG_RIP)

# Export offsets without modifying the production image.
source = b"""
bits 64
default rel
org 0x100000
dq gpu_match_pci_id, rdna_discover, rdna_bytes
%include "hal/gpu_ops.inc"
%include "drivers/amd_rdna4/discovery.inc"
%include "drivers/amd_rdna4/data.inc"
rdna_bytes: dq 0
rdna_gc_base: dq 0
rdna_mp0_base: dq 0
rdna_mp1_base: dq 0
rdna_sdma_base: dq 0
rdna_table: times RDNA_TABLE_BYTES db 0
"""
with tempfile.TemporaryDirectory() as tmp:
    asm = Path(tmp) / "probe.asm"
    asm.write_bytes(source)
    binary = asm.with_suffix(".bin")
    subprocess.run(["nasm", "-f", "bin", str(asm), "-o", str(binary)], check=True)
    image = binary.read_bytes()

match, discover, results = unpack_from("<3Q", image)
vram, size, mmio = 0x1000000000, 32 << 30, 0xe0000000
config, record, lengths = 0x200000, 0x201000, 0x202000
mu = Uc(UC_ARCH_X86, UC_MODE_64)
mu.mem_map(0x100000, 0x10000)
mu.mem_write(0x100000, image)
mu.mem_map(config, 0x3000, UC_PROT_READ)
mu.mem_map(mmio, 0x4000, UC_PROT_READ)
tmr = vram + size - 65536
mu.mem_map(tmr, 0x3000, UC_PROT_READ)


def call(entry, eax=0):
    mu.reg_write(UC_X86_REG_RAX, eax)
    mu.reg_write(UC_X86_REG_RDI, config)
    mu.reg_write(UC_X86_REG_RSI, record)
    mu.reg_write(UC_X86_REG_RDX, lengths)
    mu.reg_write(UC_X86_REG_RSP, 0x10fff8)
    mu.mem_write(0x10fff8, pack("<Q", 0x10f000))
    mu.emu_start(entry, 0x10f000, count=150000)
    assert mu.reg_read(UC_X86_REG_RIP) == 0x10f000
    return mu.reg_read(UC_X86_REG_RAX)


def fixture(version=1, wide=False, gc=12, die=160, count=1, corrupt=False):
    data = bytearray(256)
    pack_into("<IHHHH", data, 0, 0x28211407, version, 0, 0, len(data))
    pack_into("<IHHIHHH", data, 80, 0x53445049, 4, 176, 0, 1, 0, die)
    data[158] = wide
    pack_into("<HH", data, 160, 0, 4)
    offset = 164
    for i, hw in enumerate((11, 255, 1, 42)):
        pack_into("<H6B", data, offset, hw, 0, count, gc, 0, 1, 0)
        pack_into("<Q" if wide else "<I", data, offset+8, (wide << 32) + 16 + i)
        offset += 16 if wide else 12
    pack_into("<H", data, 12, 1)
    pack_into("<HHHH", data, 16 if version == 2 else 12, 80,
              sum(data[80:]) + corrupt, 176, 0)
    pack_into("<H", data, 8, sum(data[10:]))
    return data


def check(expected, data, command=2, aperture=size, registers=0x4000, mib=32768):
    mu.mem_write(config+4, pack("<H", command))
    mu.mem_write(lengths+8, pack("<Q", aperture))
    mu.mem_write(lengths+48, pack("<Q", registers))
    mu.mem_write(mmio+0xde3*4, pack("<I", mib))
    mu.mem_write(tmr, bytes(data))
    status = mu.mem_read(call(discover), 80).split(b"\0")[0].decode()
    assert status.startswith(expected), (status, expected)


for pci_id in (0x75511002, 0x75501002):
    assert call(match, pci_id)
for pci_id in (0, 0x220410de, 0x755110de, 0x744c1002):
    assert not call(match, pci_id)
mu.mem_write(config, pack("<I", 0x75511002))
mu.mem_write(config+11, b"\x03")
mu.mem_write(config+16, pack("<Q", vram | 12))
mu.mem_write(config+36, pack("<I", mmio))
mu.mem_write(record+4, pack("<IQ", 0x75511002, vram))
mu.mem_write(record+48, pack("<Q", mmio))

for version in (0, 1, 2):
    for wide in (False, True):
        check("AMD IP discovery OK", fixture(version, wide))
        bases = [(wide << 32) + 16 + n for n in range(4)]
        assert unpack("<5Q", mu.mem_read(results, 40)) == (size, *bases)

check("AMD PCI memory decoding disabled", fixture(), command=0)
check("Invalid AMD BAR", fixture(), registers=128)
check("Full VRAM aperture", fixture(), aperture=256 << 20)
check("Invalid RCC", fixture(), mib=0xffffffff)
check("Expected GC", fixture(gc=11))
damaged = fixture()
damaged[255] ^= 1
for invalid in (damaged, fixture(corrupt=True), fixture(die=254), fixture(count=255),
                fixture(version=3), bytearray(256)):
    check("Invalid AMD IP", invalid)
# RX 9070 series. Only map the discovery window at the end of 16 GiB,
# so a hard-coded R9700 offset would fault instead of reading stale data.
mu.mem_unmap(tmr, 0x3000)
rx_size = 16 << 30
tmr = vram + rx_size - 65536
mu.mem_map(tmr, 0x3000, UC_PROT_READ)
mu.mem_write(config, pack("<I", 0x75501002))
mu.mem_write(record+4, pack("<I", 0x75501002))
check("AMD IP discovery OK", fixture(2, True), aperture=rx_size, mib=16384)
assert unpack("<Q", mu.mem_read(results, 8))[0] == rx_size
check("Full VRAM aperture", fixture(), aperture=256 << 20, mib=16384)
print("Navi 48 synthetic discovery tests PASS (32 GiB and 16 GiB)")
