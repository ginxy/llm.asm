# Variant 1: Portable Flagship GPU Host (AMD Priority · NVIDIA · Universal Vulkan)

Runs **`Qwen4-35B-A3B`** at maximum speed on **AMD GPUs** (RDNA 4 `gfx1201`, RDNA 3, RDNA 2, CDNA), **NVIDIA GPUs** (CUDA 13.5 + automatic `cudart` fetch), or **any Vulkan GPU**, with automatic VRAM budgeting (`-ncmoe` hybrid CPU+GPU offload for 8–24 GB cards) and automatic backend fallback. Auto-deploy stays on Qwen4. An explicit `-Model` path is refused for a smaller family, and also when the shard set is larger than VRAM plus RAM minus 8 GiB.

See [`../README.md`](../README.md) for all variants (Split-Pane OS Shell, Raspberry Pi Kiosk / `ggml-rpc` Cluster, Headless Linux Appliance) and [`BENCHMARKS.md`](BENCHMARKS.md) for full measured numbers.

## Quick Start

```powershell
# Windows: auto-detect GPU, fetch weights if missing, launch optimal backend
.\variants\portable\deploy.ps1

# Windows: launch GPU server (:8080) + Portable llm.asm Split-Pane OS UI (:8088) together
.\variants\portable\deploy.ps1 -WithOsUi

# Windows: bring both back after the next logon (a Windows Update reboot leaves them stopped)
.\variants\portable\install-windows-logon.ps1

# Windows: run verified llama-bench microbenchmark
.\variants\portable\deploy.ps1 -Bench
```

```bash
# Linux / macOS / Raspberry Pi (auto-switches to Thin-OS shell on ARM64 <16 GB VRAM)
./variants/portable/deploy.sh --with-os-ui
```

## Key CLI Options (`deploy.ps1` / `deploy.sh`)

| Option (PS1 / SH) | Default | Description |
|---|---|---|
| `-Variant` / `--variant` | `auto` | `auto`, `amd-rocm`, `amd-vulkan`, `nvidia-cuda`, `vulkan`, `cpu` |
| `-Model` / `--model` | auto, Qwen4 quant for this VRAM | First shard of Qwen4, or another file that fits in VRAM plus RAM. Smaller families and overweight files are refused |
| `-Listen` / `--listen` | `127.0.0.1` | Bind address (use `0.0.0.0` for Raspberry Pi / LAN access) |
| `-Port` / `--port` | `8080` | OpenAI HTTP/SSE API port |
| `-Context` / `--context` | `8192` | Context window (`32768` works smoothly when GPU is exclusive) |
| `-KvQuant` / `--kv-quant` | `f16` | KV cache type (`f16` recommended on Vulkan; `q8_0` / `q4_0` optional) |
| `-MtpDepth` / `--mtp-depth` | `2` | Qwen4 Multi-Token Prediction speculative draft depth (`0` disables) |
| `-LazyMode` / `--lazy-mode` | `on` | On-demand mmap for large PLE table (`on` recommended for serving) |
| `-NCpuMoe` / `--n-cpu-moe` | `-1` (auto) | MoE layers on CPU (`0` on 24–32 GB GPUs; auto-computed for 8–20 GB GPUs) |
| `-ApiKey` / `--api-key` | *(none)* | Optional Bearer token for LAN security |
| `-WithOsUi` / `--with-os-ui` | off | Also launch Variant 2 (`variants/os-shell/llm_asm_os.py`) on `:8088` |
| `-Bench` / `--bench` | off | Run `llama-bench` (`pp512` / `tg128`) with isolated backend DLLs |

## Verified Performance Summary (`AMD Radeon AI PRO R9700`, 32 GB)

| Backend (`Qwen4-35B-A3B UD-Q5_K_XL`, `f16` KV, `lazy=on`) | `pp512` | `tg128` | Live Server (MTP `n-max=2`) |
|---|---:|---:|---:|
| `amd-vulkan` release zip `b13302` | `2,509.64 tok/s` | `103.17 tok/s` | `114.1–122.09 tok/s` |
| **`amd-vulkan` local `0da2b84` (used when built)** | — | — | **`127–140.5 tok/s`** warm |
| `amd-rocm` *(after `setup-rocm.ps1`, solo, `--device ROCm0`)* | `2,757.64 tok/s` | `75.62 tok/s` | — |

At context depth 4096, one run of the local build did `2,919 tok/s` prefill and `87 tok/s` decode. The `b13302` means at that depth were `468` and `46`. Full table: [`BENCHMARKS.md`](BENCHMARKS.md).

## Downloading Models for Different GPU Sizes

```powershell
python variants/portable/fetch_model.py --list
python variants/portable/fetch_model.py --preset qwen4-32gb   # 32 GB GPU (UD-Q5_K_XL)
python variants/portable/fetch_model.py --preset qwen4-24gb   # 24 GB GPU (UD-IQ4_XS)
python variants/portable/fetch_model.py --preset qwen4-16gb   # 16 GB GPU (UD-Q3_K_XL + auto -ncmoe)
```
