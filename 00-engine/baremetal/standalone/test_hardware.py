"""Exercise the real standalone EFI code with synthetic MMIO, clocks and FAT sectors."""
from pathlib import Path
from struct import pack, pack_into, unpack_from
import subprocess
import tempfile
import unittest

from unicorn import Uc, UC_ARCH_X86, UC_MODE_64, UC_HOOK_CODE, UC_HOOK_INSN
from unicorn.x86_const import (UC_X86_INS_IN, UC_X86_REG_EFLAGS, UC_X86_REG_RAX,
                               UC_X86_REG_RDX, UC_X86_REG_RIP, UC_X86_REG_RSP,
                               UC_X86_REG_R15)

BASE = 0x100000
DMA = 0x1000000
BUF = DMA + 0xd000
STACK = 0xf00000
STOP = STACK - 8


class Hardware(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # NASM emits offsets for both code and BSS, without a test-only EFI ABI.
        with tempfile.TemporaryDirectory(dir=".") as tmp:
            folder = Path(tmp).resolve().relative_to(Path.cwd().resolve())
            source = folder / "test.asm"
            source.write_text(f'[map symbols {folder.as_posix()}/symbols]\n%include "loader.asm"\n')
            subprocess.run(["nasm", "-f", "bin", "-DGPU_TARGET_GFX1201", "-DRDNA_STANDALONE",
                            "-w-reloc-abs-dword", "-w-reloc-abs-qword", str(source),
                            "-o", str(folder / "test.efi")], check=True)
            cls.image = (folder / "test.efi").read_bytes()
            cls.addr = {}
            for line in (folder / "symbols").read_text().splitlines():
                fields = line.split()
                if len(fields) == 3 and fields[0] == fields[1]:
                    cls.addr[fields[2]] = BASE + int(fields[0], 16)

    def setUp(self):
        self.uc = Uc(UC_ARCH_X86, UC_MODE_64)
        self.uc.mem_map(BASE, self.addr["virtual_end"] - BASE)
        self.uc.mem_write(BASE, self.image)
        self.uc.mem_map(STACK-0x4000, 0x4000)
        self.uc.mem_map(DMA, 0x40000)
        self.put("xhci_dma_pa", DMA, "Q")

    def put(self, name, value, fmt="I", offset=0):
        self.uc.mem_write(self.addr[name]+offset, pack("<"+fmt, value))

    def get(self, name, fmt="I"):
        return unpack_from("<"+fmt, self.uc.mem_read(self.addr[name], 8))[0]

    def call(self, name):
        self.uc.reg_write(UC_X86_REG_RSP, STACK-16)
        self.uc.mem_write(STACK-16, pack("<Q", STOP))
        self.uc.emu_start(self.addr[name], STOP, count=1_000_000)
        self.assertEqual(self.uc.reg_read(UC_X86_REG_RIP), STOP, "unbounded guest loop")

    def stub(self, name, callback=None):
        addr = self.addr[name]
        self.uc.mem_write(addr, b"\xc3")
        if callback:
            self.uc.hook_add(UC_HOOK_CODE, callback, begin=addr, end=addr)

    def test_stuck_timer(self):
        self.put("timer_port", 0x408, "H")
        self.uc.hook_add(UC_HOOK_INSN, lambda *_: 7, None, 1, 0, UC_X86_INS_IN)
        # Shorten just the pause between samples. Keep the real retry limit.
        pause = self.addr["net_calibrate_tsc.wait20"]
        self.assertEqual(self.uc.mem_read(pause, 5), b"\xb9\xe8\x03\0\0")
        self.uc.mem_write(pause+1, pack("<I", 1))
        self.call("net_calibrate_tsc")
        self.assertEqual(self.get("net_tsc_per_ms", "Q"), 2500000)

    def test_controller_without_mapped_bar(self):
        self.put("xhci_count", 1)
        self.put("xhci_ecam", 0x2000000, "Q")
        self.put("xhci_record", self.addr["pci_list"], "Q")
        self.put("pci_list", 0x2100000, "Q", 8)
        # Neither ECAM nor MMIO is mapped. A premature access faults Unicorn.
        self.call("xhci_kbd_init")
        self.assertEqual(self.get("xhci_active", "B"), 0)
        self.uc.mem_map(0x2000000, 4096)
        self.uc.mem_map(0x2100000, 4096)
        self.put("bar_lengths", 4096, "Q", 8)
        self.uc.mem_write(0x2100000, pack("<II", 0x40, 0x04000010))
        self.uc.mem_write(0x2100014, pack("<II", 4096, 0x800))
        self.call("xhci_kbd_init")
        self.assertEqual(self.get("xhci_active", "B"), 0)
        self.assertFalse(self.uc.mem_read(0x2000004, 1)[0] & 4, "enabled bus mastering")

    def test_stop_before_reusing_rings(self):
        # A late-starting controller is still allowed to DMA until HCHalted.
        # The second controller intentionally has an unmapped record.
        self.put("xhci_count", 2)
        self.put("xhci_ecam", 0x2000000, "Q")
        self.put("xhci_ecam", 0x2200000, "Q", 8)
        self.put("xhci_record", self.addr["pci_list"], "Q")
        self.put("pci_list", 0x2100000, "Q", 8)
        self.put("bar_lengths", 4096, "Q", 8)
        self.uc.mem_map(0x2000000, 4096)
        self.uc.mem_map(0x2100000, 4096)
        self.uc.mem_write(0x2100000, pack("<II", 0x40, 0x04000010))
        self.uc.mem_write(0x2100014, pack("<II", 0x800, 0x900))
        self.stub("xk_mdelay")
        waits = []

        def wait(uc, *_):
            waits.append(uc.mem_read(0x2100040, 1)[0] & 1)
            uc.reg_write(UC_X86_REG_RAX, int(len(waits) >= 4))

        self.stub("xk_mmio_wait", wait)
        self.call("xhci_kbd_init")
        self.assertEqual(waits, [0, 0, 0, 1, 0])
        self.assertEqual(self.get("xhci_active", "B"), 0)

    def test_device_readiness(self):
        calls = []
        self.stub("xk_mdelay")

        def scsi(uc, *_):
            op = uc.reg_read(UC_X86_REG_RDX) & 0xff
            calls.append(op)
            if op == 3:
                uc.mem_write(BUF, bytes([0x70, 0, key]))
            uc.reg_write(UC_X86_REG_RAX, int(op == 0 and len(calls) <= failures*2))
            uc.reg_write(UC_X86_REG_EFLAGS, 2)

        self.stub("disk_scsi", scsi)
        # disk_ready normally inherits r15 from trace_attach.
        self.uc.reg_write(UC_X86_REG_R15, DMA)
        for key, failures, expected in [(6, 1, [0, 3, 0]), (2, 2, [0, 3, 0, 3, 0]),
                                         (3, 1, [0, 3]), (2, 40, [0, 3]*12)]:
            calls.clear()
            self.call("disk_ready")
            self.assertEqual(calls, expected)
            self.assertEqual(bool(self.uc.reg_read(UC_X86_REG_EFLAGS) & 1), expected[-1] == 3)

    def test_volume_and_chain_bounds(self):
        # Sparse 32-sector clusters, as on a 16 KiB allocation unit stick.
        mbr, bpb, fat, directory = [bytearray(512) for _ in range(4)]
        start, count = 2048, 3_000_000
        mbr[510:] = bpb[510:] = b"\x55\xaa"
        mbr[450] = 0x0c
        pack_into("<II", mbr, 454, start, count)
        pack_into("<HBHB", bpb, 11, 512, 32, 32, 2)
        pack_into("<II", bpb, 32, count, 1024)
        pack_into("<I", bpb, 44, 2)
        bpb[82:90] = b"FAT32   "
        data = start + 32 + 2048
        directory[:11] = b"M0ABCDEFLOG"
        pack_into("<HI", directory, 26, 5, 131072)
        chain = [5, 6, 10, 9, 18, 7, 11, 20]
        for cluster, nxt in zip(chain, chain[1:] + [0x0fffffff]):
            pack_into("<I", fat, cluster*4, nxt)
        sectors = {0: mbr, start: bpb, start+32: fat, data: directory}
        self.put("trace_early", 1, "B")
        self.put("xhci_active", 1, "B")
        self.uc.mem_write(DMA+0x30000+0x1b0, pack("<I", 1))
        self.uc.mem_write(self.addr["trace_name"], b"M0ABCDEF.LOG")

        def scsi(uc, *_):
            op = uc.reg_read(UC_X86_REG_RDX) & 0xff
            self.assertIn(op, (0, 0x25, 0x28))
            if op == 0x25:
                uc.mem_write(BUF, pack(">II", start+count+65536, 512))
            elif op == 0x28:
                # An attempt to read outside the fixture fails the test.
                uc.mem_write(BUF, bytes(sectors[uc.reg_read(UC_X86_REG_RAX)]))
            uc.reg_write(UC_X86_REG_RAX, 0)
            uc.reg_write(UC_X86_REG_EFLAGS, 2)

        self.stub("disk_scsi", scsi)
        self.stub("trace_flush")
        self.call("trace_attach")
        self.assertEqual(self.get("trace_live", "B"), 1)
        mapped = unpack_from("<256I", self.uc.mem_read(self.addr["trace_lba"], 1024))
        self.assertEqual(list(mapped), [data+(c-2)*32+i for c in chain for i in range(32)])
        for field, offset, value in [(mbr, 458, count-1), (bpb, 32, count+1),
                                     (bpb, 32, 2100), (fat, 5*4, 100000),
                                     (fat, 20*4, 5), (fat, 20*4, 0x0ffffff7)]:
            saved = field[offset:offset+4]
            pack_into("<I", field, offset, value)
            self.put("trace_live", 0, "B")
            self.put("disk_index", 0)
            self.call("trace_attach")
            self.assertEqual(self.get("trace_live", "B"), 0, (offset, value))
            field[offset:offset+4] = saved


if __name__ == "__main__":
    unittest.main()
