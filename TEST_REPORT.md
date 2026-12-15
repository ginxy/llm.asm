# `llm.asm` Multi-Variant AMD / NVIDIA / Raspberry Pi — Engineering Test Report

- **Date:** December 15, 2026
- **Repository:** `https://github.com/ginxy/llm.asm` (private, branch `amd-rdna4-multi-variant`, upstream `alesha-pro/llm.asm`)
- **Primary Test Workstation:** Windows 11 · **AMD Radeon AI PRO R9700** (`1002:7551`, RDNA 4 / `gfx1201`, `32,624 MiB` VRAM, ReBAR enabled, driver `26.11.2`) · **AMD Ryzen Threadripper PRO 3955WX** (16C/32T) · **96 GiB RAM** (`98,130 MiB`)
- **Inference Engine:** Custom local Vulkan `llama.cpp` `0da2b84` (`variants/runtime/llama-vulkan-qwen4`, Qwen4 top-k row Flash Attention enabled) + `b13302` Vulkan & ROCm 10.0 (`gfx1201` libraries)

---

## 1. Executive Summary

Upstream [`alesha-pro/llm.asm`](README.md) is a Ring-0 bare-metal UEFI AI OS written in pure x86-64 NASM and NVIDIA Ampere/Ada SASS (`sm86`/`sm89`), with Linux-static `/dev/kfd` dense Qwen3 engines for AMD RDNA 2/3 (`gfx1032`/`gfx1100`). It cannot cold-boot an AMD RDNA 4 (`gfx1201`) card or run Qwen4/flagship MoE models on AMD GPUs or Windows out of the box.

This project evolved `llm.asm` into a **clean, portable, high-performance, multi-variant AI deployment suite** with **AMD priority**, full **NVIDIA CUDA** and **universal Vulkan** support, a **zero-dependency Portable `llm.asm` Split-Pane Self-Evolving OS UI**, **Raspberry Pi / small-device** deployment modes (Thin-OS Kiosk, multi-GPU `ggml-rpc` LAN cluster, offline local fallback), **headless Linux / Docker appliance** tooling, and **multi-model automatic GGUF inspection & hybrid 32 GB VRAM + 96 GB RAM serving**.

### Key Headline Results (All Measured Live on AMD Radeon AI PRO R9700)
- **Flagship Speed (`Qwen4-35B-A3B` `UD-Q5_K_XL`, 56.4B / 3B active):** **`127–140.5 tok/s`** warm live decode (MTP `n-max=2`), **`2,919.29 tok/s`** 4K-depth prefill (**6.2x faster** than stock `b13302` after compiling `0da2b84` with Qwen4 top-k row Flash Attention), **`87.28 tok/s`** 4K-depth decode (**1.9x faster**).
- **Larger 74B Model 100% Inside Qwen4's VRAM Footprint (`NVIDIA-Nemotron-3.5-Bolt-74B-A9B` `UD-Q2_K_XL`, 26.78 GiB):** Loaded in **18.5s** with zero CPU offload, **`1,360.13 tok/s`** prefill, **`68.66 tok/s`** `tg128`, **`54.61 tok/s`** live streaming.
- **Stronger 176.9B Hybrid Flagship (`Qwen3.8-Flash-Next` `UD-Q2_K_XL`, 74.12 GiB, 125B MoE + 51B PLE / 6B active):** Scores higher than `Qwen4-35B-A3B` on public Dec 2026 boards (**AA Index ~28 vs ~25**, **BenchLM 59.7 vs 57.7**, **SWE-bench Pro 62.5**). Loaded in **24.5s** across **32 GB VRAM + 27.64 GiB RAM** via automatic `--n-cpu-moe 24` + `-ot per_layer_token_embd=CPU`, delivering **`13.10 tok/s`** steady live streaming (**TTFT 1.05s**).
- **Live Self-Evolving OS Agent Tools:** Verified live on `:8088` — Qwen4 executed `set_theme("cyberpunk")` + `app_write("neonclock")` in a single turn (**478 tokens in 4.43s**, `88.91 tok/s`), hot-reloading a CSP-sandboxed interactive HTML5 app into the right pane (`F3`).

---

## 2. Architecture & Deployed Variants

| Variant | Path | Target Hardware | Purpose & Key Capabilities | One-Command Deploy |
|---|---|---|---|---|
| **1 · Portable GPU Host** | `variants/portable/` | Any **AMD** (Vulkan / ROCm 10) or **NVIDIA** (CUDA 13.5) GPU, Windows & Linux (8–32+ GB VRAM) | Auto hardware probe, binary GGUF header inspection (`resolve_model.py --inspect`), auto PLE/MTP/hybrid `--n-cpu-moe` / `-fit on`, automatic ROCm→Vulkan & CUDA→Vulkan fallback | `.\variants\portable\deploy.ps1 -WithOsUi` |
| **2 · Portable `llm.asm` OS Shell** | `variants/os-shell/` | Runs on GPU host OR Raspberry Pi / small client | Zero-dependency Python 3 stdlib split-pane OS UI: Left Chat (`[THINK]`, `/effort`, `/theme`) + Right Pane (`F1` `nvtop` GPU HUD + sparkline, `F2` 16-slot App Launcher, `F3` CSP-sandboxed Live Canvas) + agent tools | `.\variants\os-shell\launch-os.ps1` |
| **3 · Raspberry Pi & Small Devices** | `variants/rpi-appliance/` | Raspberry Pi 4/5, ARM64 SBCs, mini-PCs | **3A:** Pi Thin-OS Kiosk + LAN GPU (`127–140 tok/s`) · **3B:** Multi-GPU `ggml-rpc` LAN cluster · **3C:** Offline local Pi fallback | `python3 variants/portable/pi_client.py --host <ip>` |
| **4 · Headless Linux / Docker Appliance** | `variants/appliance/` | Dedicated minimal Linux GPU rig | Docker Compose (`amd-rocm`, `amd-vulkan`, `nvidia-cuda`, `os-ui`) and bare `systemd` auto-boot appliance | `sudo ./variants/appliance/setup-linux-appliance.sh` |
| **5 · Bare-Metal & Linux-Static Paths** | `variants/BAREMETAL.md` & `00-engine/` | Linux `/dev/kfd` (`gfx1032`/`gfx1100`), NVIDIA UEFI (`sm86`/`sm89`), x86-64 CPU (`02-baremetal-os/`) | Step-by-step operator guide for minimal Linux GPU appliance, zero-`libc` assembly engines, and UEFI bare-metal ISOs | See `variants/BAREMETAL.md` |

---

## 3. Performance Benchmarks (Measured on AMD Radeon AI PRO R9700)

### 3.1 Backend & Flag Sweep (`Qwen4-35B-A3B UD-Q5_K_XL`, `40.23 GiB`)

| Runtime & Backend | Lazy Mode | KV Cache | Depth | Prefill (`pp512`) | Decode (`tg128`) | Engineering Finding |
|---|---|---|---:|---:|---:|---|
| **`llama-vulkan-qwen4` (`0da2b84`)** *(default)* | **`on`** | **`f16`** | `0` | **`2,378.65 tok/s`** | **`104.02 tok/s`** | Includes Qwen4 top-k row Flash Attention |
| **`llama-vulkan-qwen4` (`0da2b84`)** *(default)* | **`on`** | **`f16`** | **`4096`** | **`2,919.29 tok/s`** | **`87.28 tok/s`** | **6.2x prefill / 1.9x decode vs `b13302` at 4K!** |
| `llama-vulkan` (`b13302`) | `on` | `f16` | `0` | `2,509.64 tok/s` | `103.17 tok/s` | Missing top-k row Flash Attention |
| `llama-vulkan` (`b13302`) | `on` | `f16` | `4096` | `467.58 tok/s` | `46.07 tok/s` | Severe 4K regression without `0da2b84` |
| `llama-vulkan` (`b13302`) | `off` | `f16` | `0` | `2,578.24 tok/s` | `103.44 tok/s` | **Do not use in server:** eager 40 GiB load stalls serving |
| `llama-vulkan` (`b13302`) | `on` | `q8_0` | `0` | `398.97 tok/s` | `68.64 tok/s` | **Avoid on Vulkan:** 6.3x prefill / 33% decode regression |
| `llama-rocm` (`b13302` + `rocm-10.0.0`, solo) | `on` | `f16` | `0` | `2,757.64 tok/s` | `75.62 tok/s` | Faster short prefill, slower decode than Vulkan (`75.6` vs `104`) |

### 3.2 Multi-Model Live Benchmark Comparison (3 Models Tested Live on R9700 + 96 GiB RAM)

| Model | Total / Active Params | Arch | Quant & Size | Placement | Load Time | `llama-bench` (`pp512` / `tg128`) | Live Streaming Decode | External Eval (Dec 2026) |
|---|---|---|---|---|---:|---|---:|---|
| **`Qwen4-35B-A3B`** | `56.4B / 3B` | `qwen4exp` | `UD-Q5_K_XL` (`40.23 GiB`) | 100% GPU active + PLE in RAM | `~22s` | `2,379` / `104.0` (`4K: 2,919 / 87.3`) | **`127–140.5 tok/s`** *(warm MTP)* | AA `~25` · DeepSWE `61.8` · BenchLM `57.7` |
| **`Nemotron-3.5-Bolt-74B-A9B`** | **`74.0B / 9B`** | `nemotron_h_moe` | `UD-Q2_K_XL` (`26.78 GiB`) | **100% in 32 GiB VRAM** | `18.5s` | `1,360.13` / `68.66` | **`54.61 tok/s`** *(256 tok)* | 2x MoE core in Qwen4 VRAM; strong tool-use |
| **`Qwen3.8-Flash-Next`** | **`176.9B / 6B`** | `qwen4exp` | `UD-Q2_K_XL` (`74.12 GiB`) | Hybrid: 24 GPU + 24 CPU MoE + 51B PLE lazy (`27.64 GiB` RAM) | `24.5s` | Hybrid (`--n-cpu-moe 24`) | **`13.10 tok/s`** *(TTFT `1.05s`)* | **STRONGER:** AA **`~28`** · BenchLM **`59.7`** · SWE-Pro **`62.5`** |

### 3.3 Additional Dec 2026 Models Supported in `fetch_model.py` (`variants/MODELS.md`)

- **Stronger Hybrid (32G VRAM + 96G RAM):** `GLM-5.3-Flash` (`320.8B / 18B`, MIT, DeepSWE `63.4`, Terminal-Bench `84.3`, AA `~28`, `94.9 GiB` `UD-IQ2_XXS`), `Qwen3.8-Flash-Next` (`UD-IQ4_XS`, `87.2 GiB`).
- **Larger MoE in 39–60 GiB:** `Qwen3.5-122B-A10B` (`UD-Q2_K_XL` `39.0 GiB` / `UD-IQ4_NL` `57.2 GiB`), `Nemotron-3-Super-120B-A12B` (`UD-IQ4_XS` `60.1 GiB`).
- **100%-VRAM Dense Alternatives:** `Qwen3.8-27B` (`UD-Q6_K_XL`, `23.6 GiB`, LiveCodeBench `90.3`), `Gemma-4-31B-it` (`UD-Q6_K_XL`, `25.6 GiB`, BBEH `74.4%`).
- **Multi-Node `ggml-rpc` Cluster Titans (>120 GiB, `--force`):** `MiniMax-M3` (AA `44.4`, `125.6 GiB`), `DeepSeek-V4.1-Flash` (AA `32`, `279.8 GiB`), `Kimi-K3.1-Pro` (AA `46.6`, 2.8T).

---

## 4. End-to-End Verification Matrix

| Component / Test | Method | Result |
|---|---|---|
| Hardware Prober (`probe_gpu.py --json`) | Live HIP + Vulkan + RAM probe | **PASS** — Detected `AMD Radeon AI PRO R9700` (`32,624 MiB`, `hip` + `vulkan`), `98,130 MiB` RAM, `32` threads |
| GGUF Inspector & Allowlist (`resolve_model.py --self-test` & `--inspect`) | Unit tests + live binary inspection on 3 GGUFs | **PASS** — Exact `arch`, `has_ple`, `has_mtp`, `expert_count`, `block_count`, `fits_vram_only` in `<5 ms` |
| AMD ROCm Multi-Arch Setup (`setup-rocm.ps1 -SelfTest`) | Self-test + `llama-bench --list-devices` | **PASS** — 10/10 GPU mappings (`gfx1030`–`gfx1201`), `ROCm0` detected cleanly |
| `Qwen4-35B-A3B` Live Server & Streaming (`pi_client.py`) | Live SSE streaming (`effort=high`, 256 tok) | **PASS** — `114.1 tok/s` (`b13302`) / `127–140.5 tok/s` (`0da2b84`), live `[THINK]` stream |
| `Nemotron-3.5-Bolt-74B-A9B` 100%-VRAM Test | `deploy.ps1 -Bench` + live `:18080` + `pi_client.py` | **PASS** — `1,360.13` pp512 / `68.66` tg128 / `54.61 tok/s` live, coherent code + unit tests |
| `Qwen3.8-Flash-Next` 176.9B Hybrid Test | Live `:18080` auto `--n-cpu-moe 24` + `pi_client.py` | **PASS** — Loaded in `24.5s` (`27.64 GiB` RAM), `13.10 tok/s` steady live decode, high-quality code |
| Portable `llm.asm` OS Shell (`llm_asm_os.py`) | Live `/`, `/api/telemetry`, `/api/chat`, `/apps/neonclock` | **PASS** — Executed `set_theme("cyberpunk")` + `app_write("neonclock")` in 1 turn (`4.43s`), strict CSP verified |
| Multi-GPU `ggml-rpc` Worker (`start-gpu-worker.ps1`) | Live TCP bind & client handshake on `:15052` | **PASS** — `Vulkan0: AMD Radeon AI PRO R9700` exposed over TCP RPC |
| Static Syntax Validation | `py_compile` (all `.py`) + PowerShell AST parser (all `.ps1`) | **PASS** — 0 syntax or parse errors across all files |

---

## 5. Practical Use Cases & Deployment Patterns

1. **Ultra-Fast Local Coding & Reasoning Workstation (`Qwen4-35B-A3B`, `127–140.5 tok/s`):**
   - Point VS Code / Cursor / Continue / Open WebUI / CLI agents at `http://127.0.0.1:8080/v1` for near-instant local coding completions, tool calling, and `/effort high|xhigh` reasoning with zero cloud API fees and 100% data privacy.
2. **Maximum-Intelligence Offline Deep Reasoning (`Qwen3.8-Flash-Next` 176.9B / `GLM-5.3-Flash` 320B):**
   - Switch with a single `-Model` flag when tackling complex architecture design, multi-file refactoring, or hard math/SWE problems where higher intelligence (`AA ~28`, `DeepSWE 63.4`) matters more than 100+ tok/s speed.
3. **Self-Evolving AI OS & Live Interactive Prototyping (`variants/os-shell/`):**
   - Launch `.\variants\portable\deploy.ps1 -WithOsUi` and open `http://127.0.0.1:8088` to chat with Qwen4 while it monitors GPU telemetry (`F1`), switches live themes, and writes/hot-reloads interactive HTML5/Canvas tools and visualizations into the sandboxed right pane (`F3`).
4. **Silent Raspberry Pi Desk Terminal Powered by a Closet AMD GPU Rig (`variants/rpi-appliance/` Mode 3A):**
   - Run the GPU host with `-Listen 0.0.0.0 -ApiKey <secret>` and install `install-rpi-thin-os.sh` + `kiosk-autostart.sh` on a Raspberry Pi 4/5. The Pi stays silent at ~5W while streaming `127–140 tok/s` over LAN.
5. **Pooling Multiple Cheap AMD/NVIDIA GPUs Across LAN (`variants/rpi-appliance/` Mode 3B `ggml-rpc`):**
   - Run `start-gpu-worker.ps1` / `start-gpu-worker.sh` on two or more cheap 16–32 GB AMD cards and connect them via `start-rpc-coordinator.sh` to host 125B–320B+ models (including `MiniMax-M3` or `DeepSeek-V4.1-Flash`) across combined LAN VRAM.
6. **Dedicated Zero-Desktop Linux GPU Appliance (`variants/BAREMETAL.md` Path 1):**
   - Install minimal Ubuntu/Debian Server + `amdgpu`, build `llama.cpp` Vulkan natively, and run `sudo ./variants/appliance/setup-linux-appliance.sh` for an auto-booting headless AI appliance.

---

## 6. Known Limitations & Recommendations

- **Frontier Cloud Gap:** No single 32 GB GPU local model matches closed cloud frontier models (e.g., Gemini 4 Neon) across all benchmarks. Using `Qwen4-35B-A3B` (`127–140 tok/s`) for daily interactive work and `Qwen3.8-Flash-Next` (`176.9B`, `13.1 tok/s`) or `GLM-5.3-Flash` (`320B`) for hard offline reasoning gives the strongest practical local combination on a single 32 GB AMD card + 96 GB RAM.
- **True Zero-Linux UEFI Bare Metal on RDNA 4:** Upstream `BOOTX64.EFI` supports NVIDIA Ampere/Ada (`sm86`/`sm89`) only. Running zero-Linux UEFI on AMD `gfx1201` requires implementing an AMD PSP/SMU/MES/SDMA/GPUVM driver and RDNA 4 Qwen4 ISA kernels (documented in `00-engine/kernels/gfx1201/README.md` and `variants/BAREMETAL.md`).
- **Critical Runtime Rules Verified by Benchmarks:** Always keep `-LazyMode on`, `-KvQuant f16` (on Vulkan), and use `--n-cpu-moe` (automatically computed by `deploy.ps1`/`deploy.sh`) instead of `-fit on` whenever `-ot per_layer_token_embd=CPU` is active.
