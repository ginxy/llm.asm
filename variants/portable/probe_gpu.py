"""Cross-platform GPU, VRAM, and host hardware prober for llm.asm variants.

Detects AMD (HIP/ROCm + Vulkan), NVIDIA (CUDA/nvidia-smi), and generic Vulkan
GPUs, plus system RAM and CPU thread count. Recommends the best backend with
AMD priority.

Usage:
    python probe_gpu.py          # Human-readable summary (starts with "<vendor> <name>")
    python probe_gpu.py --json   # Structured JSON for scripts and telemetry HUD
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


def get_system_ram_mib() -> int:
    system = platform.system()
    if system == "Windows":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]
        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(stat)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
            return int(stat.ullTotalPhys // (1024 * 1024))
    elif system == "Linux":
        try:
            with open("/proc/meminfo", "r", encoding="utf-8") as fh:
                for line in fh:
                    if line.startswith("MemTotal:"):
                        return int(line.split()[1]) // 1024
        except OSError:
            pass
    elif system == "Darwin":
        try:
            out = subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True, timeout=3)
            return int(out.strip()) // (1024 * 1024)
        except Exception:
            pass
    return 0


def probe_amd_hip() -> list[dict[str, Any]]:
    candidates: list[str] = []
    if platform.system() == "Windows":
        sys32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
        for dll_name in ("amdhip64_7.dll", "amdhip64_6.dll", "amdhip64.dll"):
            p = sys32 / dll_name
            if p.exists():
                candidates.append(str(p))
        # Also check bundled runtime folder next to this repo
        rocm_dir = Path(__file__).resolve().parents[1] / "runtime" / "llama-rocm"
        for dll_name in ("amdhip64_7.dll", "amdhip64_6.dll", "amdhip64.dll"):
            p = rocm_dir / dll_name
            if p.exists():
                candidates.append(str(p))
    else:
        for so_name in ("libamdhip64.so", "libamdhip64.so.7", "libamdhip64.so.6", "/opt/rocm/lib/libamdhip64.so"):
            candidates.append(so_name)

    hip = None
    dll_used = None
    for cand in candidates:
        try:
            hip = ctypes.WinDLL(cand) if platform.system() == "Windows" else ctypes.CDLL(cand)
            dll_used = cand
            break
        except OSError:
            continue
    if hip is None:
        return []

    gpus: list[dict[str, Any]] = []
    try:
        hip.hipGetDeviceCount.restype = ctypes.c_int
        hip.hipGetDeviceCount.argtypes = [ctypes.POINTER(ctypes.c_int)]
        count = ctypes.c_int(0)
        if hip.hipGetDeviceCount(ctypes.byref(count)) != 0 or count.value < 1:
            return []

        hip.hipDeviceGetName.restype = ctypes.c_int
        hip.hipDeviceGetName.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int]
        hip.hipSetDevice.restype = ctypes.c_int
        hip.hipSetDevice.argtypes = [ctypes.c_int]
        hip.hipMemGetInfo.restype = ctypes.c_int
        hip.hipMemGetInfo.argtypes = [ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)]

        for idx in range(count.value):
            name_buf = ctypes.create_string_buffer(256)
            hip.hipDeviceGetName(name_buf, 256, idx)
            name = name_buf.value.decode("utf-8", errors="replace").strip() or f"AMD HIP GPU {idx}"
            free_b = ctypes.c_size_t(0)
            total_b = ctypes.c_size_t(0)
            if hip.hipSetDevice(idx) == 0 and hip.hipMemGetInfo(ctypes.byref(free_b), ctypes.byref(total_b)) == 0:
                free_mib = int(free_b.value // (1024 * 1024))
                total_mib = int(total_b.value // (1024 * 1024))
            else:
                free_mib = 0
                total_mib = 0
            gpus.append({
                "index": idx,
                "vendor": "amd",
                "name": name,
                "vram_total_mib": total_mib,
                "vram_free_mib": free_mib,
                "api": "hip",
                "hip_lib": dll_used,
            })
    except Exception:
        return []
    return gpus


def probe_nvidia() -> list[dict[str, Any]]:
    smi = shutil.which("nvidia-smi")
    if not smi:
        return []
    try:
        out = subprocess.check_output(
            [smi, "--query-gpu=index,name,memory.total,memory.free,temperature.gpu,utilization.gpu", "--format=csv,noheader,nounits"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except Exception:
        return []
    gpus: list[dict[str, Any]] = []
    for line in out.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 4:
            continue
        try:
            idx = int(parts[0])
            total_mib = int(float(parts[2]))
            free_mib = int(float(parts[3]))
            temp_c = int(float(parts[4])) if len(parts) > 4 and parts[4].isdigit() else None
            util_pct = int(float(parts[5])) if len(parts) > 5 and parts[5].isdigit() else None
        except ValueError:
            continue
        gpus.append({
            "index": idx,
            "vendor": "nvidia",
            "name": parts[1],
            "vram_total_mib": total_mib,
            "vram_free_mib": free_mib,
            "temp_c": temp_c,
            "util_pct": util_pct,
            "api": "cuda",
        })
    return gpus


def probe_vulkan() -> list[dict[str, Any]]:
    # Prefer llama-vulkan/llama-bench --list-devices if available (gives exact VRAM)
    runtime_dir = Path(__file__).resolve().parents[1] / "runtime" / "llama-vulkan"
    bench = runtime_dir / ("llama-bench.exe" if platform.system() == "Windows" else "llama-bench")
    gpus: list[dict[str, Any]] = []
    if bench.exists():
        try:
            # Stay inside the Vulkan folder and drop GGML_BACKEND_PATH so a
            # dirty cwd cannot also load ggml-hip.dll / ggml-cuda.dll.
            env = os.environ.copy()
            env.pop("GGML_BACKEND_PATH", None)
            proc = subprocess.run(
                [str(bench), "--list-devices"],
                capture_output=True,
                text=True,
                timeout=10,
                cwd=str(bench.parent),
                env=env,
            )
            text = (proc.stdout or "") + "\n" + (proc.stderr or "")
            for m in re.finditer(r"Vulkan(\d+):\s+(.+?)\s+\((\d+)\s+MiB,\s+(\d+)\s+MiB free\)", text):
                idx = int(m.group(1))
                name = m.group(2).strip()
                total_mib = int(m.group(3))
                free_mib = int(m.group(4))
                lower = name.lower()
                if "amd" in lower or "radeon" in lower:
                    vendor = "amd"
                elif "nvidia" in lower or "geforce" in lower or "rtx" in lower or "quadro" in lower:
                    vendor = "nvidia"
                elif "intel" in lower or "arc" in lower:
                    vendor = "intel"
                else:
                    vendor = "other"
                gpus.append({
                    "index": idx,
                    "vendor": vendor,
                    "name": name,
                    "vram_total_mib": total_mib,
                    "vram_free_mib": free_mib,
                    "api": "vulkan",
                })
            if gpus:
                return gpus
        except Exception:
            pass

    vkinfo = shutil.which("vulkaninfo")
    if not vkinfo:
        return []
    try:
        out = subprocess.check_output([vkinfo, "--summary"], text=True, stderr=subprocess.DEVNULL, timeout=10)
    except Exception:
        return []
    cur: dict[str, Any] = {}
    idx = 0
    for line in out.splitlines():
        s = line.strip()
        if s.startswith("vendorID"):
            val = s.split("=")[-1].strip().lower()
            cur["vendor"] = {"0x1002": "amd", "0x10de": "nvidia", "0x8086": "intel"}.get(val, "other")
        elif s.startswith("deviceName"):
            cur["name"] = s.split("=")[-1].strip()
        elif s.startswith("deviceType"):
            cur["type"] = s.split("=")[-1].strip()
            if cur.get("name"):
                gpus.append({
                    "index": idx,
                    "vendor": cur.get("vendor", "other"),
                    "name": cur["name"],
                    "vram_total_mib": 0,
                    "vram_free_mib": 0,
                    "api": "vulkan",
                })
                idx += 1
                cur = {}
    return gpus


def probe_all(include_vulkan_bench: bool = True) -> dict[str, Any]:
    amd_hip = probe_amd_hip()
    nvidia = probe_nvidia()
    # llama-bench --list-devices initializes a second Vulkan context. The OS
    # HUD must not do that while llama-server holds the card.
    vulkan = probe_vulkan() if include_vulkan_bench else []

    # Merge unique GPUs prioritizing rich VRAM info (HIP/CUDA -> Vulkan)
    gpus: list[dict[str, Any]] = []
    seen: set[str] = set()
    for group in (amd_hip, nvidia, vulkan):
        for g in group:
            key = f"{g['vendor']}:{g['name'].lower()}"
            if key not in seen:
                seen.add(key)
                gpus.append(g)
            else:
                # Backfill VRAM if previous entry had 0
                for existing in gpus:
                    if f"{existing['vendor']}:{existing['name'].lower()}" == key:
                        if existing["vram_total_mib"] == 0 and g["vram_total_mib"] > 0:
                            existing["vram_total_mib"] = g["vram_total_mib"]
                            existing["vram_free_mib"] = g["vram_free_mib"]
                        existing.setdefault("apis", [existing["api"]])
                        if g["api"] not in existing["apis"]:
                            existing["apis"].append(g["api"])

    for g in gpus:
        g.setdefault("apis", [g["api"]])

    primary = gpus[0] if gpus else None
    has_amd = any(g["vendor"] == "amd" for g in gpus)
    has_nvidia = any(g["vendor"] == "nvidia" for g in gpus)
    has_vulkan = bool(vulkan) or any("vulkan" in g.get("apis", []) for g in gpus)

    # Check if local llama-rocm has hipblas.dll ready
    rocm_dir = Path(__file__).resolve().parents[1] / "runtime" / "llama-rocm"
    rocm_ready = (rocm_dir / ("hipblas.dll" if platform.system() == "Windows" else "libhipblas.so")).exists()

    # Recommend backend: on Windows RDNA4, Vulkan decode is faster (~106 vs 77 tok/s) and zero-SDK;
    # on Linux AMD, ROCm is preferred if /dev/kfd exists.
    if has_amd:
        if platform.system() == "Linux" and Path("/dev/kfd").exists():
            recommended = "amd-rocm"
        elif has_vulkan:
            recommended = "amd-vulkan"
        elif rocm_ready:
            recommended = "amd-rocm"
        else:
            recommended = "amd-vulkan"
    elif has_nvidia:
        recommended = "nvidia-cuda"
    elif has_vulkan:
        recommended = "vulkan"
    else:
        recommended = "cpu"

    return {
        "os": platform.system().lower(),
        "arch": platform.machine().lower(),
        "cpu_threads": os.cpu_count() or 1,
        "ram_total_mib": get_system_ram_mib(),
        "gpus": gpus,
        "primary_vendor": primary["vendor"] if primary else "cpu",
        "primary_name": primary["name"] if primary else "CPU",
        "primary_vram_mib": primary["vram_total_mib"] if primary else 0,
        "primary_vram_free_mib": primary["vram_free_mib"] if primary else 0,
        "rocm_libs_ready": rocm_ready,
        "recommended_variant": recommended,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Probe GPU and host hardware for llm.asm")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    parser.add_argument("--no-vulkan-bench", action="store_true", help="Do not run llama-bench --list-devices")
    args = parser.parse_args()
    info = probe_all(include_vulkan_bench=not args.no_vulkan_bench)
    if args.json:
        print(json.dumps(info, indent=2))
    else:
        # Backward-compatible first-line format: "<vendor> <name>"
        print(f"{info['primary_vendor']} {info['primary_name']}")


if __name__ == "__main__":
    main()
