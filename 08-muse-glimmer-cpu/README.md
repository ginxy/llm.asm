# Muse Glimmer CPU feasibility test

**Decision — keep the existing llama.cpp kernel for now.** On the six-channel
3955WX the new assembly code matched all tested outputs. At 16 threads it won
9 of 20 pairs. The median paired speed ratio was 0.994× (ggml time / assembly
time). The difference is small compared with run-to-run variability.

## Reproduce on this Windows workstation

Run from the repository root in PowerShell, with other heavy workloads idle.
The local dependencies under `variants/runtime` and `models` are gitignored.
This uses x64 Python, NumPy (tested with 2.5.3), the local llama.cpp checkout
(`llama.cpp-src` at 0da2b84 for headers and gguf-py), MinGW-w64 GCC 16.2
under `toolchain/mingw64`, and the b13636 Windows binaries under
`llama-b13636-vulkan`. The baseline is the actual Haswell CPU DLL from b13636.
The assembly uses GNU assembler Intel syntax and the Win64 ABI. The target
requires AVX2, F16C and FMA. Pinning assumes one Windows processor group.

```powershell
Get-CimInstance Win32_PhysicalMemory | Format-Table BankLabel,Capacity,ConfiguredClockSpeed
powershell -NoProfile -ExecutionPolicy Bypass -File .\08-muse-glimmer-cpu\build.ps1
python -u .\08-muse-glimmer-cpu\benchmark.py --pin
python -u .\08-muse-glimmer-cpu\benchmark.py --pin --threads 16 --reps 20
```

Omit `--pin` to let Windows choose placement. For a smoke test use
`--layers 1 --threads 1 16 --reps 2`. Use `--model PATH` to override the
default Muse-Glimmer-1.5-30B-UD-Q4_K_XL.gguf location.

## Six-channel baseline, 2026-12-22

Threadripper PRO 3955WX, 6 × 16 GiB DDR4-3200, channels A–F. The pinned
runs use the first logical processor of each of the first N physical cores
in Windows enumeration order. Smaller teams may span fewer CPU chiplets.

| Workers | ggml ms | Assembly ms | ggml / assembly | Read-only GB/s |
|---:|---:|---:|---:|---:|
| 1 | 876.139 | 826.662 | 1.060× | 21.58 |
| 4 | 305.997 | 307.697 | 0.994× | 39.65 |
| 8 | 301.718 | 302.994 | 0.996× | 38.74 |
| 12 | 222.451 | 221.872 | 1.003× | 53.74 |
| 16 | 200.996 | 195.211 | 1.030× | 53.01 |
| 16 (repeat) | 198.795 | 196.780 | 1.010× | 58.40 |

Times are medians of [six sweeps](pinned.csv) and a separate
[20-sweep repeat](repeat.csv). The table divides independent medians.
For the repeat, the middle 50% of ggml timings covered 192.8–218.7 ms
and assembly covered 190.8–212.9 ms. Read-only median was 199.7 ms.
Similar read and compute times suggest memory access and synchronization
dominate at 16 workers. This control includes the same barriers and can
experience scheduling delays. It measures effective throughput for this
layout, not peak DRAM bandwidth.

## Stock llama.cpp decode check

With b13636 (20ec61bb6), CPU-only tg32 averaged 3.06 ± 0.02 tok/s with
default scheduling and 2.97 ± 0.10 tok/s with strict pinning. These short
runs give no reason to force affinity. The Vulkan build lists Vulkan in
its backend column even when the device is none and offloading is disabled.
The new assembly kernel was only used in the separate microbenchmark.

```powershell
$model = (Get-Item models/Muse-Glimmer-1.5-30B/Muse-Glimmer-1.5-30B-UD-Q4_K_XL.gguf).FullName
$bench = '.\variants\runtime\llama-b13636-vulkan\llama-bench.exe'
& $bench -m $model --device none -ngl 0 -nopo 1 -nkvo 1 -fa 1 -p 0 -n 32 -r 3 -t 16 -C 0x0 --cpu-strict 0
& $bench -m $model --device none -ngl 0 -nopo 1 -nkvo 1 -fa 1 -p 0 -n 32 -r 3 -t 16 -C 0x55555555 --cpu-strict 1
```

The mask selects even logical processors, one per core on this machine.

## What was measured

- All 156 FFN matrices in 52 layers, grouped by gate, up and down. Each sweep
  processes 11.662590 GB of original Q4_K data in the mapped GGUF.
- One seeded Gaussian vector per projection, quantized once by ggml to Q8_K
  and reused for every layer. Before timing, every row is compared against
  the CPU DLL at the largest requested team size. Maximum absolute error
  was zero for gate (1,038,336), up (1,038,336) and down (346,112).
- One untimed warm-up per method and thread count. Both kernels use the
  same OpenMP row partitions and a barrier per matrix. The ggml baseline
  calls its single-row dot function. Assembly processes each partition
  in one call. Execution order alternates, with the read control last.
- Timing excludes worker setup, input quantization, attention, sampling and
  all other model work. The test does not cover repacked llama.cpp kernels
  or establish a full-model speedup. At 5 tokens/s the whole model would
  have 200 ms per token, about what the FFN alone uses here.

After adding the DIMMs, confirm all eight channels and their negotiated
speed, then repeat both commands. Compare absolute times as well as ratios.
Revisit integration only if assembly wins consistently on the upgraded
machine. If both kernels improve equally, keep the stock runtime.
