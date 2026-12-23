"""Workstation cold-start preflight, Unicorn digital-twin emulation, and multi-xHCI QEMU boot.

Addresses the physical cold-boot gap from Windows/Linux before rebooting:
  1. Live host firmware & hardware twin capture (ACPI FACP/MCFG/IVRS/DSDT, PCI 64-bit
     R9700 ReBAR & 5-controller xHCI topology, live USB Configuration Descriptors,
     Secure Boot check, and physical USB stick layout/SHA-256 verification).
  2. Unicorn x86-64 execution of the real BOOTX64.EFI assembly against the captured
     workstation tables (discover_acpi, ConSplitter/dual-GPU rdna_select_gop, 96 GiB +
     32 GiB BAR0 build_tables, live USB BOT disk_config, multi-controller trace_attach,
     onboard 33,504-parameter CPU model nn_test, and R9700 read-only preflight).
  3. Disposable 3-controller QEMU/OVMF cold boot (xhci0 empty, xhci1 keyboard+mouse,
     xhci2 USB boot stick, i8042=off) verifying cross-controller USB checkpoints,
     ls, cat GUIDE.TXT, Up-arrow command history, clear, CPU inference, and recover.py.
"""
from __future__ import annotations

import argparse
import ctypes
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
from struct import pack, pack_into, unpack_from
import subprocess
import sys
import tempfile
import time

from pyfatfs.PyFat import PyFat
from pyfatfs.PyFatFS import PyFatFS
from unicorn import Uc, UC_ARCH_X86, UC_MODE_64, UC_HOOK_CODE, UC_HOOK_INSN
from unicorn.x86_const import (
    UC_X86_INS_IN,
    UC_X86_REG_CR0,
    UC_X86_REG_CR4,
    UC_X86_REG_EFLAGS,
    UC_X86_REG_RAX,
    UC_X86_REG_RCX,
    UC_X86_REG_RDI,
    UC_X86_REG_RDX,
    UC_X86_REG_RIP,
    UC_X86_REG_RSI,
    UC_X86_REG_RSP,
    UC_X86_REG_R8,
    UC_X86_REG_R9,
    UC_X86_REG_R14,
    UC_X86_REG_R15,
)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from recover import decode

DEFAULT_EFI = ROOT / "build" / "standalone" / "r9700" / "EFI" / "BOOT" / "BOOTX64.EFI"
SANDISK_BOT_SS_DESC = bytes.fromhex(
    "09022c000101008070090400000208065000070581020004000630010000000705020200040006300f000000"
)


def _checksum_acpi(buf: bytearray, csum_off: int = 9) -> bytes:
    buf[csum_off] = 0
    buf[csum_off] = (-sum(buf)) & 0xFF
    return bytes(buf)


def _synthetic_wrx80_twin() -> dict:
    """Deterministic WRX80 + R9700 + 5-xHCI hardware twin for --offline / non-Windows runs."""
    dsdt = bytearray(b"DSDT" + pack("<I", 96) + bytes([2, 0]) + b"ASUS  WRX80   " + bytes(12))
    dsdt += b"\x10\x20\\_SB_\x08_S5_\x12\x07\x04\x0a\x05\x00\x00\x00"
    dsdt = bytearray(bytes(dsdt).ljust(96, b"\x00"))
    pack_into("<I", dsdt, 4, len(dsdt))
    dsdt_bytes = _checksum_acpi(dsdt)

    facp = bytearray(276)
    facp[0:4] = b"FACP"
    pack_into("<I", facp, 4, len(facp))
    facp[8] = 6
    pack_into("<I", facp, 64, 0x804)   # PM1a_CNT_BLK
    pack_into("<I", facp, 76, 0x820)   # PM_TMR_BLK
    facp[91] = 4                       # PM_TMR_LEN
    facp_bytes = _checksum_acpi(facp)

    mcfg = bytearray(60)
    mcfg[0:4] = b"MCFG"
    pack_into("<I", mcfg, 4, 60)
    mcfg[8] = 1
    pack_into("<QHBB", mcfg, 44, 0xE0000000, 0, 0x00, 0xFF)
    mcfg_bytes = _checksum_acpi(mcfg)

    ivrs = bytearray(48)
    ivrs[0:4] = b"IVRS"
    pack_into("<I", ivrs, 4, 48)
    ivrs[8] = 2
    ivrs_bytes = _checksum_acpi(ivrs)

    return {
        "live": False,
        "secure_boot": None,
        "acpi": {"FACP": facp_bytes, "MCFG": mcfg_bytes, "IVRS": ivrs_bytes, "DSDT": dsdt_bytes},
        "r9700": {
            "bdf": (67 << 8),
            "bar0": (0x10800000000, 0x800000000),
            "bar2": (0x11000000000, 0x10000000),
            "bar5": (0xF0000000, 0x80000),
        },
        "aspeed_bar0": (0xC0000000, 0x4000000),
        "xhci_bars": [
            (0x0203, 0xF2400000, 0x100000),
            (0x2300, 0xC4C00000, 0x8000),
            (0x2B01, 0xC4800000, 0x100000),
            (0x2B03, 0xC4700000, 0x100000),
            (0x3303, 0xC4E00000, 0x100000),
        ],
        "bot_desc": SANDISK_BOT_SS_DESC,
        "usb_split_controllers": True,
    }


def capture_host_twin(offline: bool = False) -> dict:
    """Read live Windows ACPI tables, PCI BARs, USB descriptors, and Secure Boot (non-elevated)."""
    twin = _synthetic_wrx80_twin()
    if offline or os.name != "nt":
        return twin

    import winreg
    from ctypes import wintypes

    k32 = ctypes.windll.kernel32
    prov = struct.unpack(">I", b"ACPI")[0]
    acpi = {}
    for sig in (b"FACP", b"MCFG", b"IVRS", b"DSDT"):
        tid = struct.unpack("<I", sig)[0]
        sz = k32.GetSystemFirmwareTable(prov, tid, None, 0)
        if sz:
            buf = ctypes.create_string_buffer(sz)
            k32.GetSystemFirmwareTable(prov, tid, buf, sz)
            acpi[sig.decode()] = buf.raw
    if {"FACP", "MCFG", "DSDT"}.issubset(acpi):
        twin["acpi"] = acpi
        twin["live"] = True

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\SecureBoot\State") as sk:
            twin["secure_boot"] = int(winreg.QueryValueEx(sk, "UEFISecureBootEnabled")[0])
    except OSError:
        pass

    def decode_cm_bars(raw: bytes) -> list[tuple[str, int, int]]:
        if not raw or len(raw) < 20:
            return []
        out = []
        count = unpack_from("<I", raw, 0)[0]
        off = 4
        for _ in range(count):
            if off + 16 > len(raw):
                break
            pcount = unpack_from("<I", raw, off + 12)[0]
            off += 16
            for _ in range(pcount):
                if off + 20 > len(raw):
                    break
                rtype, _, flags = unpack_from("<BBH", raw, off)
                start, lraw = unpack_from("<QI", raw, off + 4)
                if rtype == 3:
                    out.append(("MEM", start, lraw))
                elif rtype == 7:
                    shift = 8 if (flags & 0x200) else 16 if (flags & 0x400) else 32 if (flags & 0x800) else 0
                    out.append(("MEM", start, lraw << shift))
                off += 20
        return out

    xhci_found = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Enum\PCI") as pk:
            for i in range(winreg.QueryInfoKey(pk)[0]):
                dev = winreg.EnumKey(pk, i)
                if not any(k in dev for k in ("VEN_1002&DEV_7551", "VEN_1022&DEV_148C", "VEN_1022&DEV_149C", "VEN_1B21&DEV_3242")):
                    continue
                with winreg.OpenKey(pk, dev) as dk:
                    for j in range(winreg.QueryInfoKey(dk)[0]):
                        inst = winreg.EnumKey(dk, j)
                        with winreg.OpenKey(dk, inst) as ik:
                            try:
                                loc = winreg.QueryValueEx(ik, "LocationInformation")[0]
                            except OSError:
                                loc = ""
                            bdf = 0
                            if "(" in loc and ")" in loc:
                                nums = [int(x) for x in loc.split("(")[-1].split(")")[0].split(",") if x.strip().isdigit()]
                                if len(nums) == 3:
                                    bdf = (nums[0] << 8) | (nums[1] << 3) | nums[2]
                            try:
                                with winreg.OpenKey(ik, "Control") as ck:
                                    alloc = winreg.QueryValueEx(ck, "AllocConfig")[0]
                            except OSError:
                                continue
                            bars = [b for b in decode_cm_bars(alloc) if b[2] > 0]
                            if "VEN_1002&DEV_7551" in dev and len(bars) >= 3:
                                bars_sorted = sorted(bars, key=lambda x: x[2], reverse=True)
                                twin["r9700"] = {
                                    "bdf": bdf or (67 << 8),
                                    "bar0": (bars_sorted[0][1], bars_sorted[0][2]),
                                    "bar2": (bars_sorted[1][1], bars_sorted[1][2]),
                                    "bar5": (bars_sorted[2][1], bars_sorted[2][2]),
                                }
                            elif bars:
                                xhci_found.append((bdf, bars[0][1], bars[0][2]))
    except OSError:
        pass
    if xhci_found:
        twin["xhci_bars"] = sorted(xhci_found)

    # Capture live USB BOT Configuration Descriptor if a USB flash drive is plugged in
    guid = "{f18a0e88-c30c-11d0-8815-00a0c906bed8}"
    cls_path = rf"SYSTEM\CurrentControlSet\Control\DeviceClasses\{guid}"
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kbd_hubs, bot_hubs = set(), set()
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, cls_path) as ck:
            for i in range(winreg.QueryInfoKey(ck)[0]):
                sub = winreg.EnumKey(ck, i)
                if not sub.startswith("##?#"):
                    continue
                sym = "\\\\?\\" + sub[4:]
                h = k32.CreateFileW(sym, 0, 3, None, 3, 0, None)
                if h == wintypes.HANDLE(-1).value:
                    continue
                try:
                    nbuf = ctypes.create_string_buffer(128)
                    ret = wintypes.DWORD(0)
                    if not k32.DeviceIoControl(h, 0x220408, nbuf, len(nbuf), nbuf, len(nbuf), ctypes.byref(ret), None):
                        continue
                    for port in range(1, nbuf.raw[6] + 1):
                        cbuf = ctypes.create_string_buffer(256)
                        pack_into("<I", cbuf, 0, port)
                        if not k32.DeviceIoControl(h, 0x220448, cbuf, len(cbuf), cbuf, len(cbuf), ctypes.byref(ret), None):
                            continue
                        if unpack_from("<I", cbuf.raw, 31)[0] != 1:
                            continue
                        dbuf = ctypes.create_string_buffer(12 + 512)
                        pack_into("<IBBHHH", dbuf, 0, port, 0x80, 0x06, 0x0200, 0, 512)
                        if not k32.DeviceIoControl(h, 0x220410, dbuf, len(dbuf), dbuf, len(dbuf), ctypes.byref(ret), None) or ret.value <= 16:
                            continue
                        raw = dbuf.raw[12 : ret.value]
                        total = min(len(raw), unpack_from("<H", raw, 2)[0])
                        cfg = raw[:total]
                        if b"\x04\x00\x00\x02\x08\x06\x50" in cfg:
                            twin["bot_desc"] = cfg
                            bot_hubs.add(sym)
                        if b"\x03\x01\x01" in cfg:
                            kbd_hubs.add(sym)
                finally:
                    k32.CloseHandle(h)
    except OSError:
        pass
    if kbd_hubs and bot_hubs:
        twin["usb_split_controllers"] = not bool(kbd_hubs & bot_hubs)
    return twin


def audit_usb_stick(usb_root: Path, expected_efi: bytes) -> dict:
    """Read-only verification of the prepared FAT32 boot USB stick."""
    if not usb_root.is_dir():
        raise RuntimeError(f"USB path {usb_root} is not mounted")
    efi_path = usb_root / "EFI" / "BOOT" / "BOOTX64.EFI"
    if not efi_path.is_file():
        raise RuntimeError(f"Missing {efi_path}")
    usb_efi = efi_path.read_bytes()
    if usb_efi != expected_efi:
        raise RuntimeError(
            f"USB BOOTX64.EFI SHA-256 mismatch!\n"
            f"  USB  : {sha256(usb_efi).hexdigest().upper()}\n"
            f"  Build: {sha256(expected_efi).hexdigest().upper()}"
        )
    marker_path = usb_root / "M0LOG.ON"
    if not marker_path.is_file() or not marker_path.read_bytes().startswith(b"M0TRACE1"):
        raise RuntimeError(f"Missing or invalid {marker_path} (must start with M0TRACE1)")
    required = ["GUIDE.TXT", "R9700-checklist.pdf", "LICENSE", "LICENSE.amdgpu", "tinygrad-LICENSE"]
    missing = [name for name in required if not (usb_root / name).is_file()]
    if missing:
        raise RuntimeError(f"USB stick is missing required files: {missing}")
    logs = sorted(p.name for p in usb_root.iterdir() if p.name.upper().startswith("M0") and p.name.upper().endswith(".LOG"))
    return {
        "efi_sha256": sha256(usb_efi).hexdigest().upper(),
        "efi_bytes": len(usb_efi),
        "guide_bytes": (usb_root / "GUIDE.TXT").stat().st_size,
        "existing_logs": logs,
    }


def run_unicorn_digital_twin(efi_source_dir: Path, twin: dict) -> None:
    """Run the real standalone R9700 NASM routines against the workstation twin in Unicorn."""
    BASE = 0x100000
    STACK = 0x3F00000
    STOP = STACK - 8

    with tempfile.TemporaryDirectory(dir=str(efi_source_dir)) as tmp:
        folder = Path(tmp).resolve().relative_to(efi_source_dir.resolve())
        src = folder / "twin.asm"
        src.write_text(f'[map symbols {folder.as_posix()}/symbols]\n%include "loader.asm"\n')
        subprocess.run(
            [
                "nasm", "-f", "bin", "-DGPU_TARGET_GFX1201", "-DRDNA_STANDALONE", "-DRDNA_COMPUTE",
                "-w-reloc-abs-dword", "-w-reloc-abs-qword", str(src), "-o", str(folder / "twin.efi"),
            ],
            cwd=str(efi_source_dir),
            check=True,
        )
        image = (efi_source_dir / folder / "twin.efi").read_bytes()
        addr = {}
        for line in (efi_source_dir / folder / "symbols").read_text().splitlines():
            fields = line.split()
            if len(fields) == 3 and fields[0] == fields[1]:
                addr[fields[2]] = BASE + int(fields[0], 16)

    def new_uc() -> Uc:
        uc = Uc(UC_ARCH_X86, UC_MODE_64)
        span = ((addr["virtual_end"] - BASE) + 4095) & ~4095
        uc.mem_map(BASE, span)
        uc.mem_write(BASE, image)
        uc.mem_map(STACK - 0x10000, 0x10000)
        return uc

    def put(uc: Uc, name: str, val: int, fmt: str = "Q", off: int = 0) -> None:
        uc.mem_write(addr[name] + off, pack("<" + fmt, val))

    def get(uc: Uc, name: str, fmt: str = "Q", off: int = 0) -> int:
        sz = {"B": 1, "H": 2, "I": 4, "Q": 8}[fmt]
        return unpack_from("<" + fmt, uc.mem_read(addr[name] + off, sz))[0]

    def call(uc: Uc, fn: str, limit: int = 5_000_000) -> int:
        uc.reg_write(UC_X86_REG_RSP, STACK - 16)
        uc.mem_write(STACK - 16, pack("<Q", STOP))
        uc.emu_start(addr[fn], STOP, count=limit)
        assert uc.reg_read(UC_X86_REG_RIP) == STOP, f"{fn} did not return cleanly (RIP={uc.reg_read(UC_X86_REG_RIP):#x})"
        return uc.reg_read(UC_X86_REG_RAX)

    # --- 3A: Real Motherboard ACPI & DSDT _S5_ Execution ---
    uc = new_uc()
    ACPI_PA = 0x5000000
    uc.mem_map(ACPI_PA, 0x100000)
    dsdt = twin["acpi"]["DSDT"]
    dsdt_pa = ACPI_PA + 0x10000
    uc.mem_write(dsdt_pa, dsdt)

    facp_mod = bytearray(twin["acpi"]["FACP"])
    pack_into("<I", facp_mod, 40, dsdt_pa)
    if len(facp_mod) >= 148:
        pack_into("<Q", facp_mod, 140, dsdt_pa)
    facp_bytes = _checksum_acpi(facp_mod)
    facp_pa = ACPI_PA + 0x2000
    mcfg_pa = ACPI_PA + 0x3000
    ivrs_pa = ACPI_PA + 0x4000
    uc.mem_write(facp_pa, facp_bytes)
    uc.mem_write(mcfg_pa, twin["acpi"]["MCFG"])
    entries = [facp_pa, mcfg_pa]
    if "IVRS" in twin["acpi"]:
        uc.mem_write(ivrs_pa, twin["acpi"]["IVRS"])
        entries.append(ivrs_pa)

    xsdt = bytearray(36 + 8 * len(entries))
    xsdt[0:4] = b"XSDT"
    pack_into("<I", xsdt, 4, len(xsdt))
    xsdt[8] = 1
    for idx, ptr in enumerate(entries):
        pack_into("<Q", xsdt, 36 + 8 * idx, ptr)
    xsdt_pa = ACPI_PA + 0x1000
    uc.mem_write(xsdt_pa, _checksum_acpi(xsdt))

    rsdp = bytearray(36)
    rsdp[0:8] = b"RSD PTR "
    rsdp[15] = 2
    pack_into("<I", rsdp, 20, 36)
    pack_into("<Q", rsdp, 24, xsdt_pa)
    rsdp[8] = (-sum(rsdp[:20])) & 0xFF
    rsdp[32] = (-sum(rsdp)) & 0xFF
    rsdp_pa = ACPI_PA + 0x800
    uc.mem_write(rsdp_pa, bytes(rsdp))

    acpi_guid = uc.mem_read(addr["acpi_guid"], 16)
    cfg_table_pa = ACPI_PA + 0x400
    uc.mem_write(cfg_table_pa, bytes(acpi_guid) + pack("<Q", rsdp_pa))
    systab_pa = ACPI_PA
    uc.mem_write(systab_pa + 104, pack("<QQ", 1, cfg_table_pa))
    put(uc, "system_table", systab_pa)
    call(uc, "discover_acpi")
    assert get(uc, "mcfg") == mcfg_pa
    assert get(uc, "timer_port", "H") > 0
    assert get(uc, "pm1a", "H") > 0
    assert get(uc, "have_s5", "B") == 1, "DSDT _S5_ sleep package not recognized"

    # --- 3B: Dual-GPU + Virtual ConSplitterDxe (PixelBltOnly) GOP Selection ---
    for has_r9700_monitor in (True, False):
        uc = new_uc()
        GOP_PA = 0x5000000
        uc.mem_map(GOP_PA, 0x10000)
        for stub_fn in ("discover_acpi", "scan_pci", "read_bar_resources"):
            uc.mem_write(addr[stub_fn], b"\xc3")

        r9700_bar0, r9700_len = twin["r9700"]["bar0"]
        bmc_bar0, bmc_len = twin["aspeed_bar0"]
        r9700_bdf = twin["r9700"]["bdf"]
        bmc_bdf = 0x2A00

        # Populate pci_list[0] = BMC, pci_list[1] = R9700
        uc.mem_write(addr["pci_list"] + 0, pack("<IIQ", bmc_bdf, 0x20001A03, bmc_bar0))
        uc.mem_write(addr["bar_lengths"] + 8, pack("<Q", bmc_len))
        uc.mem_write(addr["pci_list"] + 64, pack("<IIQ", r9700_bdf, 0x75511002, r9700_bar0))
        uc.mem_write(addr["bar_lengths"] + 64 + 8, pack("<Q", r9700_len))
        put(uc, "pci_count", 2, "I")
        put(uc, "gpu_pci_record", addr["pci_list"] + 64)

        def make_gop(slot_off: int, pix_fmt: int, fb_base: int, fb_sz: int) -> int:
            base = GOP_PA + slot_off
            info = base + 0x80
            mode = base + 0x40
            pack_into("<IIII", uc_buf := bytearray(64), 0, 0, 1280, 800, pix_fmt)
            pack_into("<I", uc_buf, 32, 1280)
            uc.mem_write(info, bytes(uc_buf))
            uc.mem_write(mode, pack("<IIQQQQ", 1, 0, info, 36, fb_base, fb_sz))
            uc.mem_write(base + 24, pack("<Q", mode))
            return base

        gop_splitter = make_gop(0x1000, 3, 0, 0)  # ConSplitterDxe PixelBltOnly, FB=0
        gop_bmc = make_gop(0x1200, 1, bmc_bar0, 1280 * 800 * 4)
        gop_r9700 = make_gop(0x1400, 1, r9700_bar0 + 0x100000, 1280 * 800 * 4)
        handles = [0xA001, 0xA002] + ([0xA003] if has_r9700_monitor else [])
        handle_map = {0xA001: gop_splitter, 0xA002: gop_bmc, 0xA003: gop_r9700}
        arr_pa = GOP_PA + 0x2000
        uc.mem_write(arr_pa, pack(f"<{len(handles)}Q", *handles))

        bs_pa = GOP_PA + 0x100
        uc.mem_write(bs_pa + 72, pack("<Q", GOP_PA + 0x300))   # FreePool
        uc.mem_write(bs_pa + 152, pack("<Q", GOP_PA + 0x310))  # HandleProtocol
        uc.mem_write(bs_pa + 312, pack("<Q", GOP_PA + 0x320))  # LocateHandleBuffer
        put(uc, "bs", bs_pa)
        put(uc, "protocol", gop_splitter)

        def mock_efi(u: Uc, *_):
            target = u.reg_read(UC_X86_REG_RAX)
            if target == GOP_PA + 0x320:  # LocateHandleBuffer
                u.mem_write(u.reg_read(UC_X86_REG_RCX), pack("<Q", len(handles)))
                u.mem_write(u.reg_read(UC_X86_REG_R8), pack("<Q", arr_pa))
                u.reg_write(UC_X86_REG_RAX, 0)
            elif target == GOP_PA + 0x310:  # HandleProtocol
                h = u.reg_read(UC_X86_REG_RDI)
                u.mem_write(u.reg_read(UC_X86_REG_RDX), pack("<Q", handle_map[h]))
                u.reg_write(UC_X86_REG_RAX, 0)
            elif target == GOP_PA + 0x300:  # FreePool
                u.reg_write(UC_X86_REG_RAX, 0)

        uc.mem_write(addr["efi_call"], b"\xc3")
        uc.hook_add(UC_HOOK_CODE, mock_efi, begin=addr["efi_call"], end=addr["efi_call"])
        call(uc, "rdna_select_gop")
        chosen = get(uc, "protocol")
        if has_r9700_monitor:
            assert chosen == gop_r9700 and get(uc, "gop_owner") == r9700_bdf
        else:
            assert chosen == gop_bmc and get(uc, "gop_owner") == bmc_bdf

    # --- 3C: 96 GiB RAM + 32 GiB R9700 High-BAR Page Tables ---
    uc = new_uc()
    PT_PA = 0x6000000
    MAP_PA = 0x5000000
    uc.mem_map(PT_PA, 0x1000000)  # 16 MiB arena
    uc.mem_map(MAP_PA, 0x20000)
    put(uc, "pt_base", PT_PA)
    mcfg_win = MAP_PA + 0x10000
    uc.mem_write(mcfg_win, twin["acpi"]["MCFG"])
    put(uc, "mcfg", mcfg_win)

    # 96 GiB WRX80 memory map + runtime SPI flash MMIO
    descs = [
        (7, 0x00001000, (0x80000000 - 0x1000) >> 12, 0xF),
        (7, 0x100000000, (94 << 30) >> 12, 0xF),
        (11, 0xFF010000, 16, (1 << 63) | 1),
    ]
    for idx, (dtype, pa, pages, attr) in enumerate(descs):
        uc.mem_write(MAP_PA + idx * 48, pack("<IIQQQQ", dtype, 0, pa, 0, pages, attr))
    put(uc, "map_ptr", MAP_PA)
    put(uc, "map_len", len(descs) * 48)
    put(uc, "desc_size", 48)

    r9700 = twin["r9700"]
    uc.mem_write(addr["pci_list"], pack("<II", r9700["bdf"], 0x75511002))
    for bar_idx, key in ((0, "bar0"), (2, "bar2"), (5, "bar5")):
        b_pa, b_len = r9700[key]
        uc.mem_write(addr["pci_list"] + 8 + bar_idx * 8, pack("<Q", b_pa))
        uc.mem_write(addr["bar_lengths"] + 8 + bar_idx * 8, pack("<Q", b_len))
    for idx, (xbdf, xpa, xlen) in enumerate(twin["xhci_bars"][:8], start=1):
        uc.mem_write(addr["pci_list"] + idx * 64, pack("<IIQ", xbdf, 0x149C1022, xpa))
        uc.mem_write(addr["bar_lengths"] + idx * 64 + 8, pack("<Q", xlen))
        put(uc, "xhci_ecam", 0xE0000000 + ((xbdf >> 8) << 20), "Q", (idx - 1) * 8)
    put(uc, "pci_count", 1 + len(twin["xhci_bars"][:8]), "I")
    put(uc, "xhci_count", len(twin["xhci_bars"][:8]), "I")
    put(uc, "gpu_ecam", 0xE0000000 + ((r9700["bdf"] >> 8) << 20))
    put(uc, "fb", r9700["bar0"][0])
    put(uc, "fb_size", 0x800000)

    call(uc, "build_tables", limit=20_000_000)
    used_pt_pages = (get(uc, "pt_next") - PT_PA) // 4096
    assert 0 < used_pt_pages < 4096, f"Unexpected PT usage: {used_pt_pages}"

    def walk_pt(va: int) -> tuple[int, int]:
        table = PT_PA
        for shift in (39, 30, 21, 12):
            idx = (va >> shift) & 511
            entry = unpack_from("<Q", uc.mem_read(table + idx * 8, 8))[0]
            assert entry & 1, f"Unmapped VA {va:#x} at shift {shift}"
            if shift == 12 or (entry & 0x80):
                mask = ~((1 << shift) - 1) & 0x000FFFFFFFFFF000
                return (entry & mask) | (va & ((1 << shift) - 1)), entry & 0x1FFF
            table = entry & 0x000FFFFFFFFFF000
        raise AssertionError("unreachable")

    # GOP scanout at start of BAR0 must be WC; end of 32 GiB BAR0 must be UC
    pa0, fl0 = walk_pt(r9700["bar0"][0])
    pa_end, fl_end = walk_pt(r9700["bar0"][0] + r9700["bar0"][1] - 4)
    assert pa0 == r9700["bar0"][0] and (fl0 & 0x1080), f"Expected WC on GOP scanout: {fl0:#x}"
    assert pa_end == r9700["bar0"][0] + r9700["bar0"][1] - 4 and (fl_end & 0x18) == 0x18

    # --- 3D: Live USB Stick Descriptor + Multi-Controller Split xHCI FAT32 Attach ---
    uc = new_uc()
    DMA0, DMA1, DMA2 = 0x5000000, 0x5500000, 0x5A00000
    for d in (DMA0, DMA1, DMA2):
        uc.mem_map(d, 0x40000)
    # Test disk_config against live captured BOT descriptor
    uc.mem_write(DMA2 + 0x8000, twin["bot_desc"])
    uc.mem_write(DMA2 + 0x30000 + 0x20, pack("<I", 64))          # XS_CSZ = 64
    uc.mem_write(DMA2 + 0x30000 + 0x2C, pack("<I", 3))           # XS_SLOT = 3
    uc.mem_write(DMA2 + 0x30000 + 0xC0, pack("<Q", DMA2 + 0x10000))
    for stub_fn in ("xk_ctrl_xfer", "xk_cmd"):
        uc.mem_write(addr[stub_fn], b"\x31\xc0\xc3")             # xor eax,eax; ret
    uc.reg_write(UC_X86_REG_R15, DMA2)
    uc.reg_write(UC_X86_REG_R14, DMA2 + 0x30000)
    assert call(uc, "disk_config") == 0
    assert unpack_from("<I", uc.mem_read(DMA2 + 0x30000 + 0x1B0, 4))[0] == 3

    # Multi-controller trace_attach: DMA0 = keyboard only (like 2b:00.1),
    # DMA1 = other BOT drive without log, DMA2 = boot stick with M0ABCDEF.LOG (like 2b:00.3)!
    uc.mem_write(DMA1 + 0x30000 + 0x1B0, pack("<I", 2))
    mbr, bpb, fat, root_other, root_boot = [bytearray(512) for _ in range(5)]
    start, count = 2048, 3_000_000
    mbr[510:] = bpb[510:] = b"\x55\xaa"
    mbr[450] = 0x0C
    pack_into("<II", mbr, 454, start, count)
    pack_into("<HBHB", bpb, 11, 512, 32, 32, 2)
    pack_into("<II", bpb, 32, count, 1024)
    pack_into("<I", bpb, 44, 2)
    bpb[82:90] = b"FAT32   "
    data_lba = start + 32 + 2048
    root_boot[:11] = b"M0ABCDEFLOG"
    pack_into("<HI", root_boot, 26, 5, 131072)
    for c, nxt in zip(range(5, 13), [*range(6, 13), 0x0FFFFFFF]):
        pack_into("<I", fat, c * 4, nxt)

    put(uc, "trace_early", 1, "B")
    put(uc, "xhci_active", 1, "B")
    put(uc, "xhci_live_count", 3, "I")
    put(uc, "xhci_live_dma", DMA0, "Q", 0)
    put(uc, "xhci_live_dma", DMA1, "Q", 8)
    put(uc, "xhci_live_dma", DMA2, "Q", 16)
    uc.mem_write(addr["trace_name"], b"M0ABCDEF.LOG")
    uc.mem_write(addr["trace_flush"], b"\xc3")

    def multi_scsi(u: Uc, *_):
        cur_dma = u.reg_read(UC_X86_REG_R15)
        op = u.reg_read(UC_X86_REG_RDX) & 0xFF
        lba = u.reg_read(UC_X86_REG_RAX)
        buf = cur_dma + 0xD000
        if op == 0x25:
            u.mem_write(buf, pack(">II", start + count + 100, 512))
        elif op == 0x28:
            sec = {0: mbr, start: bpb, start + 32: fat, data_lba: root_boot if cur_dma == DMA2 else root_other}[lba]
            u.mem_write(buf, bytes(sec))
        u.reg_write(UC_X86_REG_RAX, 0)
        u.reg_write(UC_X86_REG_EFLAGS, 2)

    uc.mem_write(addr["disk_scsi"], b"\xc3")
    uc.hook_add(UC_HOOK_CODE, multi_scsi, begin=addr["disk_scsi"], end=addr["disk_scsi"])
    call(uc, "trace_attach")
    assert get(uc, "trace_live", "B") == 1
    assert get(uc, "xhci_disk_dma") == DMA2, "Failed to attach boot stick on second active xHCI controller"

    # --- 3E: Onboard 33,504-Parameter CPU Model & R9700 Cold Preflight ---
    uc = new_uc()
    uc.reg_write(UC_X86_REG_CR0, (uc.reg_read(UC_X86_REG_CR0) & ~0x4) | 0x2)
    uc.reg_write(UC_X86_REG_CR4, uc.reg_read(UC_X86_REG_CR4) | (1 << 9) | (1 << 10))
    uc.mem_write(addr["emit"], b"\xc3")
    out_chars = bytearray()
    uc.hook_add(UC_HOOK_CODE, lambda u, *_: out_chars.append(u.reg_read(UC_X86_REG_RAX) & 0xFF),
                begin=addr["emit"], end=addr["emit"])
    call(uc, "nn_test")
    assert b"CPU inference PASS / greedy decoding" in bytes(out_chars), bytes(out_chars)

    # Map R9700 discovery + MMIO + doorbell at the live workstation's 64-bit BARs
    vram_pa, vram_sz = r9700["bar0"]
    door_pa, _ = r9700["bar2"]
    mmio_pa, mmio_sz = r9700["bar5"]
    ecam_pa = 0x7000000
    uc.mem_map(ecam_pa, 4096)
    uc.mem_map(mmio_pa, mmio_sz)
    uc.mem_map(door_pa, 4096)
    uc.mem_map(vram_pa + 0x7FFFF0000, 0x10000)

    uc.mem_write(ecam_pa, pack("<IHH", 0x75511002, 2, 0))
    uc.mem_write(ecam_pa + 8, pack("<I", 0x03000000))
    uc.mem_write(ecam_pa + 16, pack("<QQ", vram_pa | 12, door_pa | 12))
    uc.mem_write(ecam_pa + 36, pack("<I", mmio_pa))
    uc.mem_write(addr["pci_list"], pack("<II", r9700["bdf"], 0x75511002))
    for off, pa, sz in ((8, vram_pa, vram_sz), (24, door_pa, 4096), (48, mmio_pa, mmio_sz)):
        uc.mem_write(addr["pci_list"] + off, pack("<Q", pa))
        uc.mem_write(addr["bar_lengths"] + off, pack("<Q", sz))
    put(uc, "gpu_pci_record", addr["pci_list"])
    put(uc, "gpu_ecam", ecam_pa)
    put(uc, "fb", bmc_bar0)
    put(uc, "fb_size", 0x400000)

    uc.mem_write(mmio_pa + 0xDE3 * 4, pack("<I", 32768))
    uc.mem_write(mmio_pa + (0xD20 + 0x12D) * 4, pack("<I", 0x2000))
    uc.mem_write(mmio_pa + (0x1A000 + 0x554) * 4, pack("<II", 0x80000, 0x807FF))
    uc.mem_write(mmio_pa + (0x16000 + 99) * 4, pack("<I", 1 << 31))

    # Build validNavi 48 GC 12.0.1 discovery table at VRAM top - 64 KiB
    disc = bytearray(512)
    blocks = [
        (11, 12, 0, 1, [0x1260, 0xA000]),
        (34, 4, 1, 0, [0x1A000]),
        (108, 6, 3, 1, [0, 20, 0xD20]),
        (255, 14, 0, 2, [0x16000]),
        (1, 14, 0, 2, [0x16000]),
        (42, 7, 0, 1, [0x100]),
    ]
    pack_into("<IHHHH", disc, 0, 0x28211407, 2, 0, 0, len(disc))
    pack_into("<IHHIHHH", disc, 80, 0x53445049, 4, 432, 0, 1, 0, 160)
    disc[158] = 1
    pack_into("<HH", disc, 160, 0, len(blocks))
    pos = 164
    for hw, maj, minor, rev, bases in blocks:
        pack_into("<H6B" + "Q" * len(bases), disc, pos, hw, 0, len(bases), maj, minor, rev, 0, *bases)
        pos += 8 + len(bases) * 8
    pack_into("<H", disc, 12, 1)
    pack_into("<HHHH", disc, 16, 80, sum(disc[80:]) & 0xFFFF, 432, 0)
    pack_into("<H", disc, 8, sum(disc[10:]) & 0xFFFF)
    uc.mem_write(vram_pa + 0x7FFFF0000, bytes(disc))

    out_chars.clear()
    call(uc, "gpu_probe")
    call(uc, "rdna_preflight")
    report = bytes(out_chars)
    assert b"AMD IP discovery OK / GC 12.0.1" in report, report
    assert b"VRAM MiB=32768" in report, report
    assert b"R9700 preflight PASS. No GPU writes issued." in report, report
    print("Unicorn workstation digital-twin cold-start checks PASS", flush=True)


def run_multi_xhci_qemu_boot(efi_bytes: bytes, guide_bytes: bytes) -> None:
    """Boot a 16 KiB-cluster MBR FAT32 clone across 3 separate PCIe xHCI controllers in QEMU."""
    code = Path(os.environ.get("OVMF_CODE", "/usr/share/OVMF/OVMF_CODE_4M.fd"))
    rom = code.read_bytes()
    if len(rom) not in (3653632, 4194304):
        raise ValueError("OVMF_CODE must point to the 4 MiB OVMF build")

    out_dir = ROOT / "build" / "standalone"
    out_dir.mkdir(parents=True, exist_ok=True)
    offset = 2048 * 512

    with tempfile.TemporaryDirectory(dir=str(out_dir)) as tmp:
        tmp_path = Path(tmp)
        bios = tmp_path / "bios.fd"
        bios.write_bytes(b"\xff" * (4194304 - len(rom)) + rom)

        # 64 MiB FAT32 partition with MBR type 0x0C at LBA 2048
        part = tmp_path / "stick.fat"
        part.touch()
        fat = PyFat()
        fat.mkfs(str(part), PyFat.FAT_TYPE_FAT32, size=64 << 20, label="CODE")
        fat.close()
        with PyFatFS(str(part)) as fs:
            fs.makedirs("EFI/BOOT")
            fs.writebytes("EFI/BOOT/BOOTX64.EFI", efi_bytes)
            fs.writebytes("M0LOG.ON", b"M0TRACE1\r\n")
            fs.writebytes("GUIDE.TXT", guide_bytes)

        disk = tmp_path / "stick.img"
        mbr = bytearray(offset)
        mbr[450] = 0x0C
        pack_into("<II", mbr, 454, 2048, part.stat().st_size // 512)
        mbr[510:512] = b"\x55\xaa"
        with disk.open("wb") as dst:
            dst.write(mbr)
            dst.write(part.read_bytes())

        log = tmp_path / "multi-xhci.log"
        # Mirror WRX80 split-xHCI topology:
        #   xhci0: empty
        #   xhci1: USB keyboard + mouse ONLY
        #   xhci2: USB mass-storage boot stick ONLY
        args = [
            "qemu-system-x86_64",
            "-machine", "q35,accel=tcg,i8042=off",
            "-cpu", "max",
            "-m", "512M",
            "-bios", str(bios),
            "-nic", "none",
            "-device", "qemu-xhci,id=xhci0",
            "-device", "qemu-xhci,id=xhci1",
            "-device", "usb-kbd,bus=xhci1.0",
            "-device", "usb-mouse,bus=xhci1.0",
            "-device", "qemu-xhci,id=xhci2",
            "-drive", f"format=raw,if=none,id=stick,file={disk}",
            "-device", "usb-storage,bus=xhci2.0,drive=stick,bootindex=1",
            "-monitor", "none",
            "-display", "none",
            "-serial", f"file:{log}",
            "-qmp", "stdio",
            "-no-reboot",
        ]

        with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL) as vm:
            def qmp(cmd: str, **kw) -> None:
                vm.stdin.write(json.dumps({"execute": cmd, "arguments": kw}).encode() + b"\n")
                vm.stdin.flush()

            def wait(marker: bytes, start: int = 0) -> bytes:
                deadline = time.monotonic() + 45
                while time.monotonic() < deadline:
                    if log.exists():
                        data = log.read_bytes()[start:]
                        if marker in data:
                            return data
                    if vm.poll() is not None:
                        break
                    time.sleep(0.1)
                tail = log.read_bytes()[-1600:] if log.exists() else b""
                raise RuntimeError(f"Multi-xHCI cold-boot test missing {marker!r}:\n{tail!r}")

            def send_keys(qcodes: list[str]) -> None:
                for qc in qcodes:
                    qmp("send-key", keys=[{"type": "qcode", "data": qc}], **{"hold-time": 75})
                    time.sleep(0.18)

            def str_to_qcodes(text: str) -> list[str]:
                mapping = {" ": "spc", ".": "dot", "-": "minus", "/": "slash"}
                return [mapping.get(ch, ch) for ch in text] + ["ret"]

            try:
                first = wait(b"m0> ")
                for marker in (
                    b"ExitBootServices OK",
                    b"USB: xHCI HID input ready",
                    b"USB checkpoints active",
                    b"Ring-0 selftest PASS",
                    b"CPU inference PASS",
                    b"Compute unavailable. Requires a cold R9700 with full ReBAR.",
                ):
                    assert marker in first, (marker, first[-1200:])

                qmp("qmp_capabilities")
                time.sleep(0.8)

                for cmd_text, expected in [
                    ("ls", b"GUIDE.TXT"),
                    ("cat guide.txt", b"First cold-boot pass"),
                    ("ask boot", b"CPU > UEFI started"),
                ]:
                    off = log.stat().st_size
                    send_keys(str_to_qcodes(cmd_text))
                    chunk = wait(b"m0> ", off)
                    assert expected in chunk, (cmd_text, chunk)

                # Test Up-arrow command history recall over USB HID on xhci1
                off = log.stat().st_size
                send_keys(["up", "ret"])
                chunk = wait(b"m0> ", off)
                assert b"ask boot" in chunk and b"CPU > UEFI started" in chunk, chunk

                for cmd_text, expected in [
                    ("clear", b"clear\r\nm0> "),
                    ("infer", b"CPU inference PASS"),
                    ("log", b"USB checkpoints active"),
                ]:
                    off = log.stat().st_size
                    send_keys(str_to_qcodes(cmd_text))
                    chunk = wait(b"m0> ", off)
                    assert expected in chunk, (cmd_text, chunk)

                send_keys(str_to_qcodes("shutdown"))
                assert vm.wait(timeout=15) == 0
            finally:
                if vm.poll() is None:
                    vm.kill()

        with PyFatFS(str(disk), offset=offset, read_only=True) as fs:
            logs = [p for p in fs.listdir("/") if p.endswith(".LOG")]
            assert len(logs) == 1, logs
            transcript = decode(logs[0], fs.readbytes(logs[0]))
            for expected in (
                b"ExitBootServices OK",
                b"USB checkpoints active",
                b"CPU inference PASS",
                b"m0> ls",
                b"m0> cat guide.txt",
                b"First cold-boot pass",
                b"ACPI S5 shutdown",
            ):
                assert expected in transcript, expected
    print("Multi-xHCI split-controller QEMU cold-boot & log recovery PASS", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("efi", nargs="?", type=Path, default=DEFAULT_EFI)
    parser.add_argument("--usb", type=Path, help="Mounted FAT32 boot USB root to verify (e.g. I:/)")
    parser.add_argument("--offline", action="store_true", help="Use deterministic WRX80+R9700 twin without host/USB queries")
    args = parser.parse_args()

    efi_path = args.efi.resolve()
    if not efi_path.is_file():
        raise SystemExit(f"Missing EFI image {efi_path}. Run standalone-r9700 first.")
    efi_bytes = efi_path.read_bytes()
    guide_path = Path(__file__).with_name("GUIDE.TXT")
    guide_bytes = guide_path.read_bytes()

    twin = capture_host_twin(offline=args.offline)
    mode = "LIVE WORKSTATION" if twin["live"] else "SYNTHETIC WRX80+R9700 FIXTURE"
    r9700 = twin["r9700"]
    print(f"[1/4] Hardware twin ({mode}):")
    print(f"      R9700 BDF={r9700['bdf']:#06x} BAR0={r9700['bar0'][0]:#x} ({r9700['bar0'][1] >> 30} GiB) "
          f"BAR2={r9700['bar2'][0]:#x} BAR5={r9700['bar5'][0]:#x}")
    print(f"      xHCI controllers={len(twin['xhci_bars'])} | keyboard/storage split across controllers={twin['usb_split_controllers']}")
    if r9700["bar0"][1] < (32 << 30):
        raise SystemExit("ERROR: R9700 BAR0 is under 32 GiB. Enable Above 4G Decoding and Re-Size BAR in BIOS.")

    if args.usb and not args.offline:
        usb_info = audit_usb_stick(args.usb, efi_bytes)
        guide_bytes = (args.usb / "GUIDE.TXT").read_bytes()
        print(f"[2/4] Physical USB stick ({args.usb}) VERIFIED:")
        print(f"      BOOTX64.EFI ({usb_info['efi_bytes']} B) SHA256={usb_info['efi_sha256']}")
        print(f"      M0LOG.ON=M0TRACE1 | GUIDE.TXT={usb_info['guide_bytes']} B | prior logs={len(usb_info['existing_logs'])}")
    else:
        print("[2/4] Physical USB stick check skipped (pass --usb X:/ to verify mounted media)")

    print("[3/4] Running Unicorn x86-64 digital-twin cold-start emulation...")
    run_unicorn_digital_twin(ROOT, twin)

    print("[4/4] Running 3-controller split-xHCI QEMU/OVMF cold-boot twin...")
    run_multi_xhci_qemu_boot(efi_bytes, guide_bytes)

    if twin["secure_boot"] == 1:
        print("\nNOTE BEFORE PHYSICAL REBOOT: Windows reports Secure Boot is currently ENABLED.")
        print("  1. Confirm BitLocker recovery key access first (manage-bde -status C:).")
        print("  2. In ASUS BIOS Setup: Boot > Secure Boot > OS Type > Other OS, then press F8 for UEFI USB.")


if __name__ == "__main__":
    main()
