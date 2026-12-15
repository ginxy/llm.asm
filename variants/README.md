# `llm.asm` Multi-Variant Deployment Suite (AMD Priority · NVIDIA · Raspberry Pi)

Upstream [`alesha-pro/llm.asm`](../README.md) boots bare-metal UEFI Ring-0 assembly strictly on **NVIDIA Ampere/Ada (`sm86`/`sm89`)**, and includes Linux-static `/dev/kfd` dense Qwen3 engines for **AMD RDNA2/RDNA3 (`gfx1032`/`gfx1100`)**.

This `variants/` suite evolves `llm.asm` into a clean, easy-to-deploy, high-performance system that runs **`Qwen4-35B-A3B`** (the floor; a larger flagship can be passed explicitly) on **AMD GPUs (priority — including RDNA 4 `gfx1201` Radeon AI PRO R9700)**, **NVIDIA GPUs**, **headless Linux appliances**, and **Raspberry Pi / small devices**.

---

## Variant Selector Matrix

| Variant | Location | Target Hardware | Stack | One-Command Deploy | Best For |
|---|---|---|---|---|---|
| **1 · Portable GPU Host** | [`variants/portable/`](portable/README.md) | Any **AMD** (Vulkan / ROCm 10) or **NVIDIA** (CUDA) GPU on Windows or Linux (8–32+ GB VRAM) | Auto-probed `llama.cpp` + MTP + auto-VRAM MoE sizing | `.\variants\portable\deploy.ps1` (Win) · `./variants/portable/deploy.sh` (Linux) | Fastest zero-bloat local server on your AMD Radeon AI PRO R9700 or any desktop GPU |
| **2 · Portable `llm.asm` OS Shell** | [`variants/os-shell/`](os-shell/README.md) | Runs on the GPU box OR any small client (Pi / laptop / browser) | Zero-dependency Python 3 stdlib split-pane OS (Chat + `nvtop` HUD + 16-slot App FS + Sandboxed Live Canvas + Agent Tools) | `.\variants\portable\deploy.ps1 -WithOsUi` | Authentic `llm.asm` self-evolving OS experience on any AMD/NVIDIA GPU |
| **3 · Raspberry Pi & Small Devices** | [`variants/rpi-appliance/`](rpi-appliance/README.md) | Raspberry Pi 4/5, ARM64 SBCs, mini-PCs | **3A:** Pi Thin-OS Kiosk + LAN GPU · **3B:** Multi-GPU `ggml-rpc` cluster · **3C:** refuses a local small model and points at the GPU host | `python3 variants/portable/pi_client.py --host <ip>` or `install-rpi-thin-os.sh` | Putting the OS on a silent Pi while cheap AMD GPU(s) do the heavy lifting over LAN |
| **4 · Headless Linux Appliance** | [`variants/appliance/`](appliance/README.md) | Dedicated headless Linux box with AMD/NVIDIA GPU | Docker Compose (`amd-rocm`, `amd-vulkan`, `nvidia-cuda`) or bare `systemd` | `docker compose -f variants/appliance/docker-compose.yml --profile amd-rocm up -d` | Zero-desktop dedicated AI server appliance |
| **5 · Native `00-engine` ASM** | [`00-engine/kernels/`](../00-engine/kernels/README.md) | Linux `amdkfd` (`gfx1032`/`gfx1100`) & NVIDIA UEFI (`sm86`/`sm89`) | Pure x86-64 NASM + hand-assembled GPU ISA | `make -C 00-engine/kernels/gfx1100` | Upstream bare-metal / zero-libc native assembly R&D |

---

## Model & Performance Guidance ("Qwen4 Floor -> Frontier Quality")

- **Default Flagship (`Qwen4-35B-A3B` `UD-Q5_K_XL`):** Keeps all routed experts, attention, DeltaNet, and MTP head on a 32 GB GPU while placing the ~11 GiB `per_layer_token_embd` (Engram/PLE) table in system RAM (`-ot per_layer_token_embd=CPU`).
- **Smaller AMD/NVIDIA GPUs (8–24 GB VRAM):** Use `python variants/portable/fetch_model.py --preset qwen4-24gb` (or `qwen4-16gb`); `deploy.ps1`/`deploy.sh` automatically enable `--n-cpu-moe` when VRAM < 22 GiB so cheap AMD cards run cleanly without OOM.
- **Maximizing Intelligence:** Use `/effort high` or `/effort xhigh` for deep Qwen4 native reasoning. A newer, larger flagship can be launched with `-Model <path>`. Auto-discover will not select Qwen3 or anything smaller.
- **Honest Capability Note:** No single 32 GB GPU local model matches cloud frontier models like Gemini 4 Neon across every benchmark, but `Qwen4-35B-A3B` `UD-Q5_K_XL` with `draft-mtp` + `reasoning_effort=high/xhigh` + live tool execution delivers the highest intelligence-per-second available locally on a 32 GB AMD card (see [`variants/portable/BENCHMARKS.md`](portable/BENCHMARKS.md)).
