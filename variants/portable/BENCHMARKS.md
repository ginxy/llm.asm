# Verified GPU Benchmarks (`variants/portable`)

- **GPU:** `AMD Radeon AI PRO R9700` (PCI `1002:7551`, RDNA 4 / `gfx1201`, `32,624 MiB` VRAM, ReBAR enabled, driver `26.11.2`)
- **Host:** Windows 11 · `AMD Ryzen Threadripper PRO 3955WX` (16C/32T) · `98,130 MiB` (~96 GiB) RAM
- **Engine:** `llama.cpp b13302` (`llama-vulkan` & `llama-rocm` + `rocm-10.0.0` `gfx1201` libraries)
- **Model:** `unsloth/Qwen4-35B-A3B-GGUF` — `Qwen4-35B-A3B-UD-Q5_K_XL` (`40.22 GiB` across 2 shards, `-ngl 999 -fa on -lm mmap -ot per_layer_token_embd=CPU`)

---

## 1. `llama-bench` Sweep (`pp512` Prefill & `tg128` Decode)

| Backend | Lazy Mode | KV Cache | Context Depth | Prefill (`pp512`) | Decode (`tg128`) | Notes |
|---|---|---|---:|---:|---:|---|
| **`amd-vulkan`** *(default)* | **`on`** | **`f16`** | `0` | **`2,509.64 tok/s`** | **`103.17 tok/s`** | **Best overall speed + instant ~22s server load** |
| `amd-vulkan` | `off` | `f16` | `0` | `2,578.24 tok/s` | `103.44 tok/s` | Do not use with `llama-server`: eager 40 GiB load stalls/degrades serving |
| `amd-vulkan` | `on` | `q8_0` | `0` | `398.97 tok/s` | `68.64 tok/s` | **Avoid on Vulkan:** 6.3x prefill & 33% decode regression vs `f16` |
| `amd-vulkan` | `on` | `f16` | `4096` | `467.58 tok/s` | `46.07 tok/s` | Sustained decode at 4K context |
| `amd-rocm` | `on` | `f16` | `0` | `2,757.64 tok/s` | `75.62 tok/s` | Solo run, `--device ROCm0`, no other server on the GPU |
| `amd-rocm` | `off` | `f16` | `0` | not solo | not solo | Shared-GPU sweep only. Do not compare its prefill with the solo row above. |
| `amd-rocm` | `on` | `q8_0` | `0` | not solo | not solo | Shared-GPU sweep only. |
| `amd-rocm` | `on` | `f16` | `4096` | not solo | not solo | Shared-GPU sweep only. |

---

## 2. Live `llama-server` Performance (`amd-vulkan`, `lazy=on`, `kv=f16`, MTP `draft-mtp` `n-max=2`)

| Workload | Measured Throughput | Details |
|---|---:|---|
| **Warm Server Decode (MTP `n-max=2`)** | **`122.09 tok/s`** | `8.19 ms/tok`, `100%` draft acceptance (`42/42` accepted, mean len `3.00`) |
| **Streaming `pi_client.py` (`effort=high`, 256 tok)** | **`114.1 tok/s`** | `TTFT 476 ms`, `2.71s` total wall time with live `[THINK]` streaming |
| **Live `llm_asm_os.py` Multi-Step Agent Tool Loop** | **`88.91 tok/s`** | `273.13 tok/s` prompt, `478` tokens in `4.43s` — executed `set_theme("cyberpunk")` + `app_write("neonclock")` + live CSP-sandboxed hot-reload |

---

## 3. Local Vulkan build `0da2b84` (Qwen4 top-k row attention)

`b13302` prints `Flash Attention over K/V rows not supported, set to disabled`. That commit is not in the `b13304` release either. A MinGW build of llama.cpp `0da2b84` does not print that warning. Same flags, same UD-Q5_K_XL, MTP `n-max=2`, exclusive GPU:

| Request | Decode | Notes |
|---|---:|---|
| First completion after load | `65.95 tok/s` | 200 tokens. Prompt `10.3 tok/s` while the graph and Engram table warm up |
| Same prompt, warm | `140.5 tok/s` | 200 tokens, draft acceptance `132/132`, mean len `3.00` |
| Different prompt, warm | `127.0 tok/s` | 128 tokens, prompt `176 tok/s` |
| After a later restart, warm | `124.2 tok/s` | 80 tokens |

One exclusive `llama-bench` run (`-r 1`, `--device Vulkan0`, same flags). `b13302` numbers are the earlier multi-rep means.

| Test | `b13302` | `0da2b84` |
|---|---:|---:|
| `pp512` | `2,509.64` | `2,378.65` |
| `tg128` | `103.17` | `104.02` |
| `pp512` at depth 4096 | `467.58` | `2,919.29` |
| `tg128` at depth 4096 | `46.07` | `87.28` |

`deploy.ps1` uses `variants/runtime/llama-vulkan-qwen4` when that binary is present, and the `b13302` zip otherwise. No `llama-bench` sweep was run on this build.

---

## Key Takeaways Locked Into `deploy.ps1` / `deploy.sh`

1. **`amd-vulkan` is the Windows RDNA 4 default because decode is faster:** about **103–114 tok/s** versus **76 tok/s** on ROCm. A solo ROCm run is faster at prefill (**2,758** vs **2,510 tok/s**). An earlier ROCm prefill near 600 tok/s was measured while another server held the GPU and is not the solo rate.
2. **`-LazyMode on` is mandatory for serving:** Keeps server startup around ~22s and avoids Windows memory-pressure stalls caused by eagerly loading the 11+ GiB PLE table.
3. **`-KvQuant f16` is mandatory on Vulkan:** Quantizing KV to `q8_0` on Vulkan drops `pp512` from `2,510 tok/s` to `399 tok/s`.
4. **MTP `n-max=2` lifts real decode from `103 tok/s` to `114–122 tok/s`** with zero quality loss.
