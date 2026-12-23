"""Run the NASM GFX1201 machine code through the Windows AMD driver for comparison."""
import ctypes as c
from pathlib import Path
import math
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'drivers' / 'amd_rdna4'))
from firmware import kernel

hip = c.WinDLL("amdhip64_7.dll")
comgr = c.WinDLL("amd_comgr_3.dll")
handle = c.c_void_p


def check(status):
    if status:
        raise RuntimeError(f"AMD API error {status}")


def get_data(outputs, kind):
    data, size = handle(), c.c_size_t()
    check(comgr.amd_comgr_action_data_get_data(outputs, kind, 0, c.byref(data)))
    check(comgr.amd_comgr_get_data(data, c.byref(size), None))
    buf = c.create_string_buffer(size.value)
    check(comgr.amd_comgr_get_data(data, c.byref(size), buf))
    check(comgr.amd_comgr_release_data(data))
    return buf.raw


def code_object(blob, arguments, vgprs):
    # Copy the NASM descriptor and instructions verbatim except for the
    # descriptor-to-text relocation, which is resolved by the ELF linker.
    lds, _, size = struct.unpack_from("<III", blob)
    entry, = struct.unpack_from("<Q", blob, 16)

    def emit(data):
        return ".byte " + ",".join(map(str, data))

    args = ""
    for offset, kind in arguments:
        width = 8 if kind == "global_buffer" else 4
        args += f"      - .offset: {offset}\n        .size: {width}\n        .value_kind: {kind}\n"
        if width == 8:
            args += "        .address_space: global\n"
    asm = f"""
.text
.globl smoke
.protected smoke
.type smoke,@function
.p2align 8
smoke:
{emit(blob[entry:])}
.size smoke, .-smoke
.section .rodata
.globl smoke.kd
.protected smoke.kd
.type smoke.kd,@object
.p2align 6
smoke.kd:
{emit(blob[:16])}
.quad smoke - smoke.kd
{emit(blob[24:64])}
.size smoke.kd, 64
.amdgpu_metadata
---
amdhsa.version: [ 1, 2 ]
amdhsa.kernels:
  - .name: smoke
    .symbol: smoke.kd
    .kernarg_segment_size: {size}
    .group_segment_fixed_size: {lds}
    .private_segment_fixed_size: 0
    .kernarg_segment_align: 8
    .wavefront_size: 32
    .sgpr_count: 32
    .vgpr_count: {vgprs}
    .max_flat_workgroup_size: 256
    .args:
{args}...
.end_amdgpu_metadata
""".encode()
    info, source = handle(), handle()
    datasets = [handle() for _ in range(3)]
    check(comgr.amd_comgr_create_action_info(c.byref(info)))
    check(comgr.amd_comgr_action_info_set_isa_name(info, b"amdgcn-amd-amdhsa--gfx1201"))
    check(comgr.amd_comgr_action_info_set_logging(info, True))
    for data in datasets:
        check(comgr.amd_comgr_create_data_set(c.byref(data)))
    check(comgr.amd_comgr_create_data(1, c.byref(source)))
    check(comgr.amd_comgr_set_data(source, len(asm), asm))
    check(comgr.amd_comgr_set_data_name(source, b"smoke.s"))
    check(comgr.amd_comgr_data_set_add(datasets[0], source))
    check(comgr.amd_comgr_release_data(source))
    try:
        for i, action in enumerate((8, 7)):  # assemble, link executable
            rc = comgr.amd_comgr_do_action(action, info, datasets[i], datasets[i+1])
            if rc:
                raise RuntimeError(get_data(datasets[i+1], 5).decode())
        result = get_data(datasets[-1], 8)
        if blob[entry:] not in result:
            raise ValueError("ELF does not contain the NASM text")
        return result
    finally:
        for data in datasets:
            comgr.amd_comgr_destroy_data_set(data)
        comgr.amd_comgr_destroy_action_info(info)


def launch(image, blocks, *args):
    module, fn = handle(), handle()
    check(hip.hipModuleLoadData(c.byref(module), image))
    try:
        check(hip.hipModuleGetFunction(c.byref(fn), module, b"smoke"))
        params = (handle * len(args))(*(c.addressof(arg) for arg in args))
        check(hip.hipModuleLaunchKernel(fn, blocks, 1, 1, 256, 1, 1, 0, None, params, None))
        check(hip.hipDeviceSynchronize())
    finally:
        check(hip.hipModuleUnload(module))


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--probe"]):
        raise SystemExit("Usage: rdna4_hip.py [--probe]")
    check(hip.hipSetDevice(0))
    name = c.create_string_buffer(256)
    check(hip.hipDeviceGetName(name, 256, 0))
    print(name.value.decode(), flush=True)
    if b"R9700" not in name.value:
        raise SystemExit("Expected an R9700")
    if sys.argv[1:]:
        raise SystemExit(0)
    code = code_object(kernel("hello"), [(0, "global_buffer"), (8, "by_value")], 3)
    dst = handle()
    check(hip.hipMalloc(c.byref(dst), 4096))
    try:
        launch(code, 4, dst, c.c_uint(17))
        data = (c.c_uint * 1024)()
        check(hip.hipMemcpy(data, dst, 4096, 2))
        for i, value in enumerate(data):
            if value != i*3+17:
                raise ValueError((i, value))
        print("hello PASS (1024 results)")
    finally:
        check(hip.hipFree(dst))

    buffers = []
    code = code_object(kernel("rmsnorm"), [(0, "global_buffer"), (8, "global_buffer"),
                                           (16, "global_buffer"), (24, "by_value"), (28, "by_value")], 16)
    n = 1024
    vector = c.c_float * n
    x = vector(*((i % 17 - 8) / 8 for i in range(n)))
    w = vector(*((i % 5 + 1) / 4 for i in range(n)))
    y = vector()
    eps = 1e-5
    try:
        for host in (x, w, y):
            ptr = handle()
            check(hip.hipMalloc(c.byref(ptr), c.sizeof(host)))
            buffers.append(ptr)
            check(hip.hipMemcpy(ptr, host, c.sizeof(host), 1))
        launch(code, 1, *buffers, c.c_uint(n), c.c_float(eps))
        check(hip.hipMemcpy(y, buffers[2], c.sizeof(y), 2))
        norm = math.sqrt(sum(v*v for v in x) / n + eps)
        errors = [abs(y[i] - x[i]*w[i]/norm) for i in range(n)]
        if not all(error < 1e-5 for error in errors):
            raise ValueError("RMSNorm mismatch")
        print(f"RMSNorm PASS ({n} floats, maximum absolute error {max(errors):.3g})")
    finally:
        for ptr in buffers:
            check(hip.hipFree(ptr))
