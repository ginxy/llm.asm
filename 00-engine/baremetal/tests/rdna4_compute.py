"""Exercise the native driver with synthetic MMIO. No GPU or privileged access.

The model checks requests before supplying responses. It never executes an
AMD instruction. Use rdna4_hip.py to independently check the ISA on a card.
"""
import math
from pathlib import Path
from struct import pack, pack_into, unpack, unpack_from
import subprocess
import tempfile

from unicorn import Uc, UC_ARCH_X86, UC_MODE_64, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RSP, UC_X86_REG_RIP

source = b"""
bits 64
default rel
org 0x100000
%define RDNA_COMPUTE
%define RDNA_POLL_LIMIT 32
%macro say 1
%endmacro
dq rdna_run,compute_delay,compute_stage,compute_used
emit_serial_only:
puts:
hex:
nl:
    ret
%include "drivers/amd_rdna4/discovery.inc"
%include "drivers/amd_rdna4/compute.inc"
%include "drivers/amd_rdna4/data.inc"
gpu_pci_record: dq 0x501000
gpu_ecam: dq 0x500000
pci_list equ 0x501000
bar_lengths equ 0x502000
fb: dq 0x80000000
fb_size: dq 0x400000
rdna_bytes: dq 0
rdna_gc_base: dq 0
rdna_mp0_base: dq 0
rdna_mp1_base: dq 0
rdna_sdma_base: dq 0
rdna_table: times RDNA_TABLE_BYTES db 0
compute_ip: times 256 dq 0
compute_stride: dd 0
compute_sdma: dd 0
compute_stage: dd 0
compute_detail: dd 0
compute_used: db 0
compute_dry: db 0
"""
with tempfile.TemporaryDirectory() as tmp:
    binary = Path(tmp) / "test.bin"
    asm = binary.with_suffix(".asm")
    asm.write_bytes(source)
    subprocess.run(["nasm", "-w-ea-absolute", "-f", "bin", "-o", str(binary), str(asm)], check=True)
    image = binary.read_bytes()
entry, delay, stage, used = unpack_from("<4Q", image)
payload = Path("build/rdna4.bin").read_bytes()
config, record, lengths = 0x500000, 0x501000, 0x502000
vram, mmio, door = 0x1000000000, 0x90000000, 0xa0000000
work = vram + 0x7f0000000
mc, va = 0x807f0000000, 0x400000000000
mp, mm, gc = mmio + 0x16000*4, mmio + 0x1a000*4, mmio + 0x1260*4


def table(mode):
    blocks = [(11, 12, 0, 1, [0x1260, 0xa000]), (34, 4, 1, 0, [0x1a000]),
              (108, 6, 3, 1, [0, 20, 0xd20]), (255, 14, 0, 2, [0x16000]),
              (1, 14, 0, 2, [0x16000]), (42, 7, 0, int(mode != "sdma0"), [0x100])]
    if mode == "bad-segment":
        blocks[0][-1][1] = 0x1ffff
    if mode == "wrong-psp":
        blocks[3] = (255, 14, 0, 3, [0x16000])
    data = bytearray(512)
    pack_into("<IHHHH", data, 0, 0x28211407, 2, 0, 0, len(data))
    pack_into("<IHHIHHH", data, 80, 0x53445049, 4, 432, 0, 1, 0, 160)
    data[158] = 1
    pack_into("<HH", data, 160, 0, len(blocks))
    pos = 164
    for hw, major, minor, rev, bases in blocks:
        pack_into("<H6B" + "Q"*len(bases), data, pos, hw, 0, len(bases), major, minor, rev, 0, *bases)
        pos += 8 + len(bases)*8
    pack_into("<H", data, 12, 1)
    pack_into("<HHHH", data, 16, 80, sum(data[80:]), 432, 0)
    pack_into("<H", data, 8, sum(data[10:]))
    return bytes(data)


def run(mode, expected):
    mu = Uc(UC_ARCH_X86, UC_MODE_64)
    mu.mem_map(0x100000, 0x500000)
    mu.mem_write(0x100000, image)
    mu.mem_write(delay, b"\xc3")  # no hardware settling time in the model
    for addr, size in [(mmio, 0x80000), (door, 4096), (work, 0x200000), (vram+0x7ffff0000, 0x10000)]:
        mu.mem_map(addr, size)

    def put(addr, value, fmt="I"):
        mu.mem_write(addr, pack("<"+fmt, value))

    def get(addr, fmt="I"):
        return unpack("<"+fmt, mu.mem_read(addr, 8 if fmt == "Q" else 4))[0]

    put(config, 0x75511002)
    put(config+4, 2)
    put(config+8, 0x03000000)
    put(config+16, vram | 12, "Q")
    put(config+24, door | 12, "Q")
    put(config+36, mmio)
    put(record+4, 0x75511002)
    for offset, addr, size in ((8, vram, 1 << 35), (24, door, 4096), (48, mmio, 0x80000)):
        put(record+offset, addr, "Q")
        put(lengths+offset, size, "Q")
    put(mmio+0xde3*4, 32768)
    put(mmio+(0xd20+0x12d)*4, 0x2000)
    put(mm+0x554*4, 0x80000)
    put(mm+0x555*4, 0x807ff)
    put(mm+0x586*4, 1)
    put(mp+99*4, 1 << 31)
    if mode == "busy":
        put(mp+135*4, 65536)
    if mode == "alive":
        put(mp+145*4, 1)
        put(mp+128*4, 1 << 31)
    mu.mem_write(vram+0x7ffff0000, table(mode))
    writes, loads, boot, smu = [], [], [], []

    def respond(uc, access, addr, size, value, user):
        writes.append(addr)
        if addr == mm+0x598*4:
            assert get(work+0x120000, "Q") == 0x7f0121001
            assert get(work+0x123000+0x131*8, "Q") == 0x80c00007f0131071
            put(mm+0x5aa*4, 1)
        elif addr == mp+99*4:
            assert get(mp+100*4) == mc >> 20
            boot.append(value)
            # Respond on the next read. Unicorn commits the current write
            # after this callback, so a read hook supplies the ready bit.
            if value == 0x20000:
                put(mp+145*4, 1)
                put(mp+128*4, 1 << 31)
        elif addr == mp+128*4:
            assert value == 0x20000 and get(mp+133*4, "Q") == mc+0x100000
        elif addr == mp+131*4:
            frame = work + 0x100000 + (value-16)*4
            cmd = work + 0x110000
            assert get(frame, "Q") == mc+0x110000
            assert get(frame+12, "Q") == mc+0x111000
            opcode, kind = get(cmd+8), get(cmd+40)
            loads.append((opcode, kind))
            if opcode != 33:
                assert get(cmd+28, "Q") == mc
                length = get(cmd+36)
                assert length and bytes(mu.mem_read(work, length)) in payload
                if kind == 0x47:
                    assert length == (47616 if mode == "sdma0" else 46848)
            else:
                put(mmio+(0xa000+0x4e7c)*4, 1 << 31)
            if mode == "psp-error":
                put(cmd+864, 0x55)
            if mode != "timeout":
                put(work+0x111000, get(frame+20))
        elif addr == mp+0x282*4:
            smu.append(value)
            put(mp+0x29a*4, 1)
        elif addr == gc+0x1658*4:
            put(gc+0x166a*4, 1)
        elif addr == door+24:
            assert size == 8 and get(work+0x132008, "Q") == value
            assert get(gc+0x1fab*4) == 1
            assert get(gc+0x1fa9*4, "Q") == mc+0x130000
            assert get(gc+0x1fb1*4, "Q") == (va+0x131000) >> 8
            assert mu.mem_read(work+0x140000, 8192) == payload[:8192]
            ring = unpack("<"+"I"*value, mu.mem_read(work+0x131000, value*4))
            assert value == 92, value
            for idx, blocks in enumerate((4, 1)):
                pkt = ring[46*idx:46*idx+46]
                assert pkt[:2] == (0xc0027600, 0x20c)
                assert pkt[2] + (pkt[3] << 32) == (va+0x140100+4096*idx) >> 8
                assert pkt[6:8] == (0xe00c0000+idx, 132+idx*32768)
                assert pkt[33:38] == (0xc0031500, blocks, 1, 1, 0x8005)
                assert pkt[38] == 0xc0064900
            x, w = (unpack("<1024f", mu.mem_read(work+o, 4096)) for o in (0x144000, 0x145000))
            norm = math.sqrt(sum(v*v for v in x)/1024 + 1e-5)
            mu.mem_write(work+0x143000, pack("<1024I", *(3*i+17 for i in range(1024))))
            assert mu.mem_read(work+0x146000, 4096) == pack("<I", 0x7fc00000)*1024
            output = pack("<1024f", *(a*b/norm for a, b in zip(x, w)))
            if mode == "unwritten-zero":
                # Leave the first true zero (lane 8) untouched.
                mu.mem_write(work+0x146000, output[:32])
                mu.mem_write(work+0x146024, output[36:])
            elif mode == "clobbered":
                mu.mem_write(work+0x144000, bytes(4096))
                mu.mem_write(work+0x146000, bytes(4096))
            else:
                mu.mem_write(work+0x146000, output)
            if mode == "nan":
                put(work+0x146004, 0x7fc00000)
            put(work+0x132018, 0x1201)
            if mode != "no-fence":
                put(work+0x132010, 0x1201)

    def ready(uc, access, addr, size, value, user):
        put(addr, 1 << 31)

    for addr in [mp+99*4, mp+128*4]:
        mu.hook_add(UC_HOOK_MEM_READ, ready, begin=addr, end=addr)
    for addr, size in [(mmio, 0x80000), (door, 4096)]:
        mu.hook_add(UC_HOOK_MEM_WRITE, respond, begin=addr, end=addr+size-1)

    def call():
        mu.reg_write(UC_X86_REG_RSP, 0x4ffff8)
        put(0x4ffff8, 0x4f0000, "Q")
        mu.emu_start(entry, 0x4f0000, count=5000000)
        assert mu.reg_read(UC_X86_REG_RIP) == 0x4f0000
        return mu.mem_read(mu.reg_read(UC_X86_REG_RAX), 96).split(b"\0")[0].decode()

    if mode == "cold":
        mu.mem_write(used+1, b"\x01")
        assert call().startswith("R9700 preflight PASS")
        assert not writes and not mu.mem_read(used, 1)[0]
        assert mu.mem_read(work, 0x200000) == bytes(0x200000)
        mu.mem_write(used+1, b"\x00")
    result = call()
    assert result.startswith(expected), (mode, result, hex(get(stage)), hex(get(stage+4)))
    if mode in ("clobbered", "unwritten-zero"):
        assert get(stage) == 7 and get(stage+4) == (8 if mode == "unwritten-zero" else 0)
    if mode in ("busy", "wrong-psp", "bad-segment"):
        assert not writes and not mu.mem_read(used, 1)[0]
    else:
        before = len(writes)
        assert call().startswith("Compute already attempted") and len(writes) == before
        if mode in ("timeout", "psp-error"):
            assert not smu and len(loads) == 1
        else:
            assert len(boot) == (0 if mode == "alive" else 7)
            assert loads == [(32, 0)] + [(6, k) for k in (18,71,87,90,88,92,89,94,68,69,26,48,8)] + [(33, 0)]
            assert smu == [14,15,6] and writes[-1] == door+24
    print(mode, "PASS")


for case in ("bad-segment", "wrong-psp"):
    run(case, "Compute stopped. Unsupported")
run("busy", "Compute refused")
for case in ("cold", "alive", "sdma0"):
    run(case, "R9700 compute PASS")
for case in ("timeout", "psp-error", "nan", "no-fence", "unwritten-zero", "clobbered"):
    run(case, "Compute stopped. Power cycle")
