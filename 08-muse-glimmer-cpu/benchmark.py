"""Windows b13636 CPU microbenchmark on mapped Muse GGUF tensors."""
import argparse
import ctypes as ct
import os
from pathlib import Path
import sys
import struct
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RUNTIME = ROOT / "variants/runtime"
sys.path.insert(0, str(RUNTIME / "llama.cpp-src/gguf-py"))
import gguf

P = ct.c_void_p
I = ct.c_int


class Traits(ct.Structure):
    _fields_ = [("quantize", P), ("dot", P), ("activation", I), ("rows", ct.c_int64)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, default=ROOT / "models/Muse-Glimmer-1.5-30B/Muse-Glimmer-1.5-30B-UD-Q4_K_XL.gguf")
    parser.add_argument("--reps", type=int, default=6)
    parser.add_argument("--pin", action="store_true", help="one worker per physical core")
    parser.add_argument("--layers", type=int, default=52)
    parser.add_argument("--threads", type=int, nargs="+", default=[1, 4, 8, 12, 16])
    args = parser.parse_args()
    if not (1 <= args.layers <= 52 and args.reps > 0 and all(1 <= t <= 32 for t in args.threads)):
        parser.error("invalid layers, reps or threads")
    masks = None
    if args.pin:
        info = ct.windll.kernel32.GetLogicalProcessorInformation
        size = ct.c_ulong()
        info(None, ct.byref(size))
        buf = ct.create_string_buffer(size.value)
        if not info(buf, ct.byref(size)):
            raise ct.WinError()
        cores = [m & -m for m, rel in struct.iter_unpack("<QI20x", buf.raw) if rel == 0]
        if len(cores) < max(args.threads):
            parser.error("more threads than cores")
        masks = (ct.c_size_t * len(cores))(*cores)
        print("Core masks:", *(hex(m) for m in cores))
    dll_dir = RUNTIME / "llama-b13636-vulkan"
    with os.add_dll_directory(str(dll_dir)):
        cpu = ct.CDLL(str(dll_dir / "ggml-cpu-haswell.dll"))
        cpu.ggml_cpu_init()
    with os.add_dll_directory(str(RUNTIME / "toolchain/mingw64/bin")):
        sweep = ct.CDLL(str(HERE / "build/bench.dll")).sweep
    sweep.argtypes = [P, P, I, P, P, I, I, I, P]
    sweep.restype = ct.c_double
    traits = cpu.ggml_get_type_traits_cpu
    traits.argtypes = [I]
    traits.restype = ct.POINTER(Traits)
    q4 = traits(12).contents
    q8 = traits(15).contents
    if q4.activation != 15 or q4.rows != 1 or not q4.dot or not q8.quantize:
        raise RuntimeError("unexpected CPU type traits")
    quantize = ct.CFUNCTYPE(None, P, P, ct.c_int64)(q8.quantize)
    model = gguf.GGUFReader(str(args.model))
    tensors = {t.name: t for t in model.tensors}
    rng = np.random.default_rng(3955)
    cases = []
    for name in ("gate", "up", "down"):
        cols, rows = (19968, 6656) if name == "down" else (6656, 19968)
        weights = (P * args.layers)()
        for i in range(args.layers):
            tensor = tensors[f"blk.{i}.ffn_{name}.weight"]
            if (tensor.tensor_type.name != "Q4_K" or tuple(tensor.shape) != (cols, rows)
                    or tensor.data.nbytes != rows * cols // 256 * 144 or not tensor.data.flags.c_contiguous):
                raise ValueError(tensor.name)
            weights[i] = tensor.data.ctypes.data
        x = rng.standard_normal(cols, dtype=np.float32)
        a = ct.create_string_buffer(cols // 256 * 292)
        quantize(x.ctypes.data, a, cols)
        out = np.full(rows * args.layers, np.nan, dtype=np.float32)
        cases.append((weights, args.layers, a, out, cols, rows))
        ref = out.copy()
        for fn, dest in [(q4.dot, ref), (None, out)]:
            if sweep(fn, weights, args.layers, a, dest.ctypes.data, cols, rows, max(args.threads), masks) < 0:
                raise RuntimeError("worker count or affinity error")
        np.testing.assert_allclose(out, ref, rtol=1e-5, atol=1e-5, equal_nan=False)
        print(f"{name}: {len(out)} rows max_abs={np.max(np.abs(out-ref)):.8g}")

    gb = args.layers * 6656 * 19968 * 144 / 256 / 1e9
    print(f"{args.layers} layers, {3*gb:.6f} GB per sweep, {args.reps} repetitions")
    print("threads,rep,kernel,gate_ms,up_ms,down_ms,total_ms,GB_per_s")
    for threads in args.threads:
        times = np.empty((args.reps, 3))
        for rep in range(-1, args.reps):
            for k in ([0, 1, 2] if rep % 2 == 0 else [1, 0, 2]):
                ms = [1000 * sweep(q4.dot if k == 0 else None, w, n, None if k == 2 else a,
                                   y.ctypes.data, c, r, threads, masks)
                      for w, n, a, y, c, r in cases]
                if min(ms) <= 0:
                    raise RuntimeError("worker count, affinity or timing error")
                if rep >= 0:
                    times[rep, k] = sum(ms)
                    print(threads, rep+1, ("ggml", "asm", "read")[k], *(f"{v:.3f}" for v in ms),
                          f"{sum(ms):.3f}", f"{3000*gb/sum(ms):.3f}", sep=",")
        base, asm, read = np.median(times, axis=0)
        print(f"{threads}T median ggml={base:.3f} ms asm={asm:.3f} ms ratio={base/asm:.4f}x read={3000*gb/read:.2f} GB/s")


if __name__ == "__main__":
    main()
