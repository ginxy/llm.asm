# Multi-Model Evaluation & Deployment Guide (December 2026)

This guide compares the strongest open-weight models available on **Hugging Face** and **Ollama** (as of December 2026) against **`Qwen4-35B-A3B`**, showing which models are **stronger**, which **larger models fit into Qwen4's VRAM/RAM footprint**, and **live measured speeds** on your **AMD Radeon AI PRO R9700 (32 GiB VRAM) + 96 GiB RAM (Threadripper PRO 3955WX)**.

---

## 1. Live Verified Models on This Machine (AMD Radeon AI PRO R9700 + 96 GiB RAM)

All three models below are downloaded locally in `models/`, auto-inspected by [`resolve_model.py`](portable/resolve_model.py), and verified live through [`deploy.ps1`](portable/deploy.ps1) + `llama-vulkan-qwen4` (`0da2b84`):

| Model (Installed Locally) | Params (Total / Active) | Arch | Quant & Disk Size | Placement | Load Time | `llama-bench` (`pp512` / `tg128`) | Live Streaming Decode | External Eval vs Qwen4 |
|---|---|---|---|---|---:|---|---:|---|
| **`Qwen4-35B-A3B`** *(default)* | `56.4B` (35B MoE + 21B PLE) / **`3B`** | `qwen4exp` | `UD-Q5_K_XL` (`40.23 GiB`) | 100% GPU active weights + PLE in RAM (`-ot`) | `~22s` | `2,379–2,510` / `104.0 tok/s` (`4K: 2,919 / 87.3`) | **`127–140.5 tok/s`** *(warm MTP `n-max=2`)* | **Baseline:** AA ~25 · DeepSWE `61.8` · BenchLM `57.7` |
| **`NVIDIA-Nemotron-3.5-Bolt-74B-A9B`** | **`74.0B`** (496 experts) / **`9B`** | `nemotron_h_moe` | `UD-Q2_K_XL` (`26.78 GiB`) | **100% inside 32 GiB VRAM** (zero CPU offload!) | `18.5s` | `1,360.13` / `68.66 tok/s` | **`54.61 tok/s`** *(cold 1st turn, 256 tok)* | **2x MoE params inside Qwen4's VRAM**; AA ~21.4, strong local tool-use |
| **`Qwen3.8-Flash-Next`** | **`176.9B`** (125B MoE + 51B PLE, 512 experts) / **`6B`** | `qwen4exp` | `UD-Q2_K_XL` (`74.12 GiB`) | **Hybrid:** 24 GPU + 24 CPU MoE layers + 51B PLE lazy mmap (`27.64 GiB` RAM) | `24.5s` | Hybrid (`--n-cpu-moe 24`) | **`13.10 tok/s`** *(steady, TTFT `1.05s`)* | **STRONGER than Qwen4:** AA **`~28`** (+3) · BenchLM **`59.7`** (+2) · SWE-Pro **`62.5`** |

### Instant 1-Command Model Switching

```powershell
# 1. Default Speed King (Qwen4-35B-A3B, 127-140.5 tok/s warm MTP)
.\variants\portable\deploy.ps1 -WithOsUi

# 2. Larger 74B Model 100% in VRAM (Nemotron-3.5-Bolt-74B-A9B, 68.7 tok/s bench / 54.6 tok/s live)
.\variants\portable\deploy.ps1 -Model models\NVIDIA-Nemotron-3.5-Bolt-74B-A9B\NVIDIA-Nemotron-3.5-Bolt-74B-A9B-UD-Q2_K_XL.gguf -WithOsUi

# 3. STRONGER 176.9B Hybrid Flagship (Qwen3.8-Flash-Next, AA ~28, auto --n-cpu-moe 24, 13.1 tok/s live)
.\variants\portable\deploy.ps1 -Model models\Qwen3.8-Flash-Next\UD-Q2_K_XL\Qwen3.8-Flash-Next-UD-Q2_K_XL-00001-of-00004.gguf -WithOsUi
```

---

## 2. Complete December 2026 Open-Weight Catalog (`fetch_model.py --list`)

All architectures below are natively supported by `variants/runtime/llama-vulkan-qwen4` (`0da2b84`).

### Tier 1 — All-VRAM Speed King (Default)
| Preset | Hugging Face Repo & Quant | Size | Target Hardware | Key Benchmarks |
|---|---|---:|---|---|
| `qwen4-32gb` | `unsloth/Qwen4-35B-A3B-GGUF` (`UD-Q5_K_XL`) | `40.2 GiB` | 32 GB VRAM (R9700) | AA ~25, DeepSWE 61.8, AIME25 ~94.2 |
| `qwen4-24gb` | `unsloth/Qwen4-35B-A3B-GGUF` (`UD-IQ4_XS`) | `29.8 GiB` | 24 GB VRAM (RTX 3090 / 7900 XTX) | Matches upstream `llm.asm` bare-metal quant |
| `qwen4-16gb` | `unsloth/Qwen4-35B-A3B-GGUF` (`UD-Q3_K_XL`) | `27.8 GiB` | 16 GB VRAM + auto `-ncmoe` | Budget AMD/NVIDIA cards |
| `qwen4-quality` | `unsloth/Qwen4-35B-A3B-GGUF` (`UD-Q6_K_XL`) | `46.5 GiB` | 32 GB VRAM + RAM | Near-lossless 6-bit Qwen4 |

### Tier 2 — Stronger Than `Qwen4-35B-A3B` (Fits 32 GB VRAM + 96 GB RAM Hybrid)
| Preset | Hugging Face Repo & Quant | Total / Active | Size | Why It Beats `Qwen4-35B-A3B` |
|---|---|---|---:|---|
| `qwen38-flash-next` | `unsloth/Qwen3.8-Flash-Next-GGUF` (`UD-Q2_K_XL`) | `176.9B / 6B` | `74.1 GiB` | **AA ~28 vs 25**, **BenchLM 59.7 vs 57.7**, **SWE-bench Pro 62.5**, **MathVision 95.7** (verified live @ `13.1 tok/s`!) |
| `qwen38-flash-next-iq4` | `unsloth/Qwen3.8-Flash-Next-GGUF` (`UD-IQ4_XS`) | `176.9B / 6B` | `87.2 GiB` | Higher 4-bit precision of `Qwen3.8-Flash-Next` in 128 GB combined memory |
| `glm53-flash` | `unsloth/GLM-5.3-Flash-GGUF` (`UD-IQ2_XXS`) | `320.8B / 18B` | `94.9 GiB` | **DeepSWE 63.4 vs 61.8**, **Terminal-Bench 2.1 84.3**, **AA ~28**, MIT license |
| `glm53-flash-q2xl` | `unsloth/GLM-5.3-Flash-GGUF` (`UD-Q2_K_XL`) | `320.8B / 18B` | `101.3 GiB` | Higher-precision 2-bit `GLM-5.3-Flash` (tight 128 GB hybrid fit) |

### Tier 3 — Larger MoE Models Squeezed Into Qwen4's ~27–60 GiB Footprint
| Preset | Hugging Face Repo & Quant | Total / Active | Size | Placement on R9700 (32G + 96G) |
|---|---|---|---:|---|
| `nemotron-74b-vram` | `unsloth/NVIDIA-Nemotron-3.5-Bolt-74B-A9B-GGUF` (`UD-Q2_K_XL`) | `74.0B / 9B` | `26.8 GiB` | **100% VRAM** (verified live @ `68.7` bench / `54.6 tok/s` live!) |
| `nemotron-74b-q4` | `unsloth/NVIDIA-Nemotron-3.5-Bolt-74B-A9B-GGUF` (`UD-Q4_K_XL`) | `74.0B / 9B` | `46.8 GiB` | Hybrid (`-fit on`: ~30G VRAM + ~17G RAM) |
| `qwen35-122b-vram` | `unsloth/Qwen3.5-122B-A10B-GGUF` (`UD-Q2_K_XL`) | `122.1B / 10B` | `39.0 GiB` | Same ~40 GiB footprint as Qwen4 (`-fit on`) |
| `qwen35-122b-iq4` | `unsloth/Qwen3.5-122B-A10B-GGUF` (`UD-IQ4_NL`) | `122.1B / 10B` | `57.2 GiB` | 4-bit 122B MoE hybrid (`-fit on`) |
| `nemotron-120b` | `unsloth/NVIDIA-Nemotron-3-Super-120B-A12B-GGUF` (`UD-IQ4_XS`) | `120B / 12B` | `60.1 GiB` | 4-bit 120B MoE hybrid (`-fit on`) |

### Tier 4 — 100%-VRAM Dense Alternatives (27B–31B, All Parameters Active)
| Preset | Hugging Face Repo & Quant | Params | Size | Highlights |
|---|---|---|---:|---|
| `qwen38-27b` | `unsloth/Qwen3.8-27B-GGUF` (`UD-Q6_K_XL`) | `27.3B` Dense | `23.6 GiB` | **SWE-bench Pro 61.7**, **LiveCodeBench 90.3**, **Terminal-Bench 73.0** (100% VRAM) |
| `gemma4-31b` | `unsloth/gemma-4-31B-it-GGUF` (`UD-Q6_K_XL`) | `30.7B` Dense | `25.6 GiB` | **BigBench Extra Hard 74.4%**, **Tau2 76.9%** (100% VRAM) |

### Tier 5 — Multi-Node `ggml-rpc` Cluster Titans (>120 GiB Single-Box Limit)
Pass `--force` to `fetch_model.py` if deploying across 2+ machines with [`variants/rpi-appliance/`](rpi-appliance/README.md) Mode 3B (`ggml-rpc-server`):
- **`minimax-m3`** (`unsloth/MiniMax-M3-GGUF`, `UD-IQ2_XXS`, `125.6 GiB`): AA Index **44.4** (needs ~160 GB+ combined RAM+VRAM).
- **`deepseek-v41-flash`** (`unsloth/DeepSeek-V4.1-Flash-1214-GGUF`, `UD-IQ2_XXS`, `279.8 GiB`): AA Index **32**, 552B MoE.
- **`kimi-k31-pro`** (`unsloth/Kimi-K3-GGUF`, `500+ GiB`): AA Index **46.6**, 2.8T / 104B active.

---

## 3. How `deploy.ps1` / `deploy.sh` Auto-Configures Any Model

`resolve_model.py --inspect` reads the binary GGUF header in `<5 ms` and automatically applies the right runtime strategy:
- **`has_ple = true`** (`Qwen4-35B-A3B`, `Qwen3.8-Flash-Next`): adds `-ot per_layer_token_embd=CPU --lazy-mode on`.
- **`has_mtp = true`** (`Qwen4-35B-A3B`): enables `--spec-type draft-mtp --spec-draft-n-max 2`.
- **`fits_vram_only = false` & `has_ple = true`** (`Qwen3.8-Flash-Next`): automatically computes `--n-cpu-moe` from `block_count`, `est_gpu_gib`, and real free VRAM (avoids `llama.cpp`'s `-fit` vs `-ot` conflict!).
- **`fits_vram_only = false` & `has_ple = false`** (`GLM-5.3-Flash`, `Qwen3.5-122B`, `Nemotron-74B Q4`): enables `-ngl auto -fit on -fitt 1024`.
