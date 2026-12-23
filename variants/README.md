# `llm.asm` Multi-Variant Deployment Suite (AMD Priority · NVIDIA · Raspberry Pi)

The [assembly engine](../00-engine/README.md) includes NVIDIA UEFI inference, AMD Polaris bring-up and Linux KFD engines for RDNA 2, 3 and 4. This fork also provides a [Navi 48 UEFI console](../00-engine/baremetal/drivers/amd_rdna4/README.md) for the Radeon AI PRO R9700 and RX 9070 series.

This `variants/` suite evolves `llm.asm` into a clean, easy-to-deploy, high-performance system that runs **`Qwen4-35B-A3B`** on **AMD GPUs (priority — including RDNA 4 `gfx1201` Radeon AI PRO R9700)**, **NVIDIA GPUs**, **headless Linux appliances**, and **Raspberry Pi / small devices**. A larger file is accepted only when the whole shard set fits in VRAM plus RAM, minus 8 GiB. The stronger Dec 2026 weights do not.

---

## Variant Selector Matrix

| Variant | Location | Target Hardware | Stack | One-Command Deploy | Best For |
|---|---|---|---|---|---|
| **1 · Portable GPU Host** | [`variants/portable/`](portable/README.md) | Any **AMD** (Vulkan / ROCm 10) or **NVIDIA** (CUDA) GPU on Windows or Linux (8–32+ GB VRAM) | Auto-probed `llama.cpp` + MTP + auto-VRAM MoE sizing | `.\variants\portable\deploy.ps1` (Win) · `./variants/portable/deploy.sh` (Linux) | Fastest zero-bloat local server on your AMD Radeon AI PRO R9700 or any desktop GPU |
| **2 · Portable `llm.asm` OS Shell** | [`variants/os-shell/`](os-shell/README.md) | Runs on the GPU box OR any small client (Pi / laptop / browser) | Zero-dependency Python 3 stdlib split-pane OS (Chat + `nvtop` HUD + 16-slot App FS + Sandboxed Live Canvas + Agent Tools) | `.\variants\portable\deploy.ps1 -WithOsUi` | Authentic `llm.asm` self-evolving OS experience on any AMD/NVIDIA GPU |
| **3 · Raspberry Pi & Small Devices** | [`variants/rpi-appliance/`](rpi-appliance/README.md) | Raspberry Pi 4/5, ARM64 SBCs, mini-PCs | **3A:** Pi Thin-OS Kiosk + LAN GPU · **3B:** Multi-GPU `ggml-rpc` cluster · **3C:** refuses a local small model and points at the GPU host | `python3 variants/portable/pi_client.py --host <ip>` or `install-rpi-thin-os.sh` | Putting the OS on a silent Pi while cheap AMD GPU(s) do the heavy lifting over LAN |
| **4 · Headless Linux Appliance** | [`variants/appliance/`](appliance/README.md) | Dedicated headless Linux box with AMD/NVIDIA GPU | Docker Compose (`amd-rocm`, `amd-vulkan`, `nvidia-cuda`) or bare `systemd` | `docker compose -f variants/appliance/docker-compose.yml --profile amd-rocm up -d` | Zero-desktop dedicated AI server appliance |
| **5 · Native `00-engine` ASM** | [`00-engine/kernels/`](../00-engine/kernels/README.md) | Linux `amdkfd` (`gfx1032`/`gfx1100`/`gfx1201`), NVIDIA UEFI and AMD UEFI diagnostics | Pure x86-64 NASM + hand-assembled GPU ISA | `make -C 00-engine/kernels/gfx1100` | Upstream bare-metal / zero-libc native assembly R&D |

---

## Model & Performance Guidance ("Qwen4 Floor -> Stronger & Larger Models")

- **Full Multi-Model Guide:** [`MODELS.md`](MODELS.md) · **Bare-Metal & Linux-Static Guide:** [`BAREMETAL.md`](BAREMETAL.md) · **Full Test Report:** [`../TEST_REPORT.md`](../TEST_REPORT.md) / [`../TEST_REPORT.pdf`](../TEST_REPORT.pdf).
- **Default All-VRAM Speed King (`Qwen4-35B-A3B` `UD-Q5_K_XL`):** `127–140.5 tok/s` warm MTP decode on R9700 (`2,919 tok/s` 4K prefill via local `0da2b84` Vulkan build).
- **Stronger Hybrid Flagships (32 GB VRAM + 96 GB RAM):** `Qwen3.8-Flash-Next` (`176.9B / 6B` active, AA ~28 vs ~25, BenchLM 59.7 vs 57.7 — verified live at **`13.1 tok/s`** via auto `--n-cpu-moe 24`) and `GLM-5.3-Flash` (`320.8B / 18B`, DeepSWE `63.4`, MIT).
- **Larger Model 100% Inside Qwen4's VRAM:** `NVIDIA-Nemotron-3.5-Bolt-74B-A9B` (`UD-Q2_K_XL`, `26.78 GiB`, 74B/9B active — verified live at **`68.66 tok/s`** bench / **`54.61 tok/s`** live streaming).
- **Smaller AMD/NVIDIA GPUs (8–24 GB VRAM):** Use `python variants/portable/fetch_model.py --preset qwen4-24gb` (or `qwen4-16gb`); `deploy.ps1`/`deploy.sh` automatically compute hybrid VRAM+RAM offload.
- **Multi-Node Cluster Titans (>120 GiB):** `MiniMax-M3` (AA `44.4`, `125.6 GiB`), `DeepSeek-V4.1-Flash` (AA `32`, `279.8 GiB`), and `Kimi-K3.1-Pro` (AA `46.6`) require 2+ nodes via [`variants/rpi-appliance/`](rpi-appliance/README.md) Mode 3B (`ggml-rpc`) and are downloadable with `fetch_model.py --force`.
