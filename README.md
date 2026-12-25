<div align="center">

# llm.asm

### Beyond Linux. Beyond CUDA. Beyond the Operating System.

**A self-evolving Ring-0 AI operating system and GPU inference engine written in pure x86-64 NASM and hand-assembled NVIDIA Ampere SASS.**  
Boots straight onto an RTX 3090 from UEFI with **zero Linux, zero CUDA, zero NVIDIA driver, and zero `libc`** — running **`Qwen4-35B-A3B`** (`64K` context in `22 GB` VRAM) while writing, compiling, and hot-reloading live Ring-0 C apps in a split-pane framebuffer as you interact with them.  
**Extended by Fabrizio Esposito ([@ginxy](https://github.com/ginxy))** with an **AMD GPU port** (RDNA 4 `gfx1201` Radeon AI PRO R9700, Vulkan & ROCm 10, plus NVIDIA CUDA), **Raspberry Pi & small-device deployments** (Thin-OS Kiosk & `ggml-rpc` cluster), a **Portable Split-Pane OS Shell**, and an **updated December 2026 multi-model catalog** (up to `176.9B`–`320.8B` hybrid & `ggml-rpc` cluster models).

**Radeon AI PRO R9700 status** &middot; [UEFI to Ring 0 in QEMU works without a guest OS kernel](#amd-ring-0-boot-and-gpu-tests). The [standalone AMD edition](00-engine/baremetal/standalone/README.md) generates short diagnostic responses on the CPU and records USB logs. Native Radeon model inference remains unimplemented. The bare-metal inference results above are for the RTX 3090.

[![Architecture](https://img.shields.io/badge/arch-x86--64%20NASM%20%2B%20SM86%20SASS-38bdf8?style=flat-square)](00-engine/)
[![AMD & RPi Suite](https://img.shields.io/badge/variants-AMD%20RDNA4%20%C2%B7%20RPi%20%C2%B7%20Multi--Model-ef4444?style=flat-square)](variants/README.md)
[![Boot](https://img.shields.io/badge/boot-UEFI%20Ring--0%20%7C%20Zero%20Linux-4ade80?style=flat-square)](00-engine/baremetal/)
[![Dependencies](https://img.shields.io/badge/runtime%20deps-0%20libc%20%C2%B7%200%20CUDA%20%C2%B7%200%20Linux-22d3ee?style=flat-square)](CONTRIBUTING.md)
[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/license-PolyForm%20Noncommercial%201.0.0-f59e0b?style=flat-square)](LICENSE)
[![GitHub stars](https://img.shields.io/github/stars/alesha-pro/llm.asm?style=flat-square&color=a78bfa)](https://github.com/alesha-pro/llm.asm/stargazers)
[![X / Twitter](https://img.shields.io/badge/X-@superalesha-000000?style=flat-square&logo=x&logoColor=white)](https://x.com/superalesha)
[![Sister Repo: weird-silicon](https://img.shields.io/badge/sister%20repo-weird--silicon-ec4899?style=flat-square)](https://github.com/alesha-pro/weird-silicon)

[AMD · RPi · Models](#amd-gpu-raspberry-pi--multi-model-suite) · [Flagship OS](#beyond-the-os-self-evolving-bare-metal-ai) · [Performance](#verified-bare-metal-performance) · [Architecture](#boot-to-gpu-to-app-architecture) · [Quick Start](#quick-start) · [What Else Is in This Repo](#what-else-is-in-this-repo) · [Ecosystem](#ecosystem) · [Contributing](#contributing)

Also check out [**`alesha-pro/weird-silicon`**](https://github.com/alesha-pro/weird-silicon) for 5 more hardware-level AI experiments (H.264 decoder CNNs, Linux MMU page-table fine-tuning, 0-VRAM `LOP3.LUT` SASS nets, GF(2) CRC32 code resurrection, and 7.4 kbps zero-client-AI talking heads) · Follow on X: [**`@superalesha`**](https://x.com/superalesha)

<!-- Drop upcoming bare-metal Qwen4-35B-A3B live coding & hot-reload demo video/GIF here -->
<img src="assets/llm-asm-qwen4-cyberpunk.png" alt="llm.asm running Qwen4-35B-A3B bare-metal on RTX 3090 with live cyberpunk theme and nvtop GPU HUD" width="900" />

<sub><i>Live <code>1280x800</code> UEFI GOP framebuffer of <code>llm.asm</code> running <code>Qwen4-35B-A3B</code> at <b>149.0 tok/s</b> (<code>PEAK 150.6</code>) with live <code>set_theme(preset=cyberpunk)</code> + <code>nvtop</code> GPU HUD, <code>22398 / 24576 MiB</code> VRAM, <code>x86-64 Ring0 (ZERO OS)</code>, and <code>192.168.1.204:8080 [e1000]</code>.</i></sub>

</div>

---

## AMD GPU, Raspberry Pi & Multi-Model Suite

> **Contributions by Fabrizio Esposito ([@ginxy](https://github.com/ginxy))** on branch [`amd-rdna4-multi-variant`](https://github.com/ginxy/llm.asm/tree/amd-rdna4-multi-variant), extending upstream [`alesha-pro/llm.asm`](https://github.com/alesha-pro/llm.asm) with Navi 48 UEFI support and an AMD-first, Raspberry Pi–ready, multi-model deployment suite.

### AMD Ring-0 boot and GPU tests

[Prepare a physical R9700 boot stick](R9700_USB_BOOT.md) &middot; [Design a compact AMD inference appliance](AMD_AI_APPLIANCE.md)

**[Boot the standalone CPU model](00-engine/baremetal/standalone/README.md)** for a single offline test. The USB image runs the Ring-0 self-test, verifies next-word generation in assembly, checks GPU discovery and network status, and records a fresh `M0xxxxxx.LOG` on supported FAT32 media with `M0LOG.ON`. The R9700 edition also checks preflight. Try `ask boot`, `infer` and `log`, then `shutdown`. This small model covers 12 diagnostic topics. For open-ended chat use the separate companion below.

**[Try the local diagnostic assistant](00-engine/baremetal/agent/README.md)** from the Ring-0 console. From `00-engine/baremetal`, run `python agent/build.py` and launch [start-rdna4-agent.cmd](00-engine/baremetal/start-rdna4-agent.cmd) or `python agent/run.py --auto`. With a local llama.cpp server on port 18080, the assistant checks boot status and can choose a read-only follow-up report. Try `diag Which network adapter did you find?` or `ask Why is the GPU missing?`. The model runs on the companion PC over serial. No GPU initialization or USB drive is required.

**QEMU boots the AMD image directly from UEFI into the assembly shell.** After `ExitBootServices`, the guest uses its own CPU page tables, interrupt handlers and keyboard driver. There is no Linux or Windows kernel in the guest. QEMU itself runs on the host OS.

| Test | Where the work runs | Verified result |
| --- | --- | --- |
| [UEFI boot and `selftest`](00-engine/baremetal/drivers/amd_rdna4/README.md#see-the-boot-screen-in-a-virtual-machine) | QEMU virtual CPU and VGA | Ring-0 shell, keyboard, reboot and shutdown passed. |
| [Standalone CPU model and USB logging](00-engine/baremetal/standalone/README.md) | NASM on the guest CPU with embedded weights and a native xHCI storage driver | QEMU verified 12 topics, USB keyboard input, two boot logs, disabled logging and rejection of changed sectors. Physical testing pending. |
| [Interactive assistant](00-engine/baremetal/agent/README.md) | QEMU guest via COM1 to a local llama.cpp server | `cascade-long` selected the PCI report, distinguished the e1000 and offline runs, and answered `17 + 25` correctly in both. |
| [QEMU with Windows HIP](00-engine/baremetal/drivers/amd_rdna4/README.md#test-the-r9700-from-qemu-on-windows) | The guest requests two tests. A Windows helper submits them to the physical R9700 through the AMD driver. | All 1,024 integers matched. Maximum RMSNorm error was 7.87e-8 across 1,024 floats. |
| [QEMU `infer` command](00-engine/baremetal/drivers/amd_rdna4/README.md#test-hosted-model-inference) | The guest sends a fixed prompt to the active local model. The tested Windows llama.cpp server used Vulkan with some weights on the CPU. | Qwen4 and Nemotron Labs Cascade 3 both returned `42` for `17 + 25`. The host log identifies the active model. |
| [Standalone R9700 test](00-engine/baremetal/drivers/amd_rdna4/README.md#physical-test-sequence) | The experimental EFI attempts to initialize the card and submit the two tests itself. | Simulated device tests passed. Physical cold boot and GPU execution remain unverified. |
| Direct model inference on the R9700 from EFI | Would require native weight loading, inference and token generation | Not implemented. |

Here, a **GPU kernel** is a small program such as RMSNorm that runs on the GPU. A successful GPU kernel test does not establish that a whole model can generate text.

For the QEMU test, run `make -C 00-engine/baremetal TARGET=amd-rdna4 hip-iso`, launch [start-r9700-compute.cmd](00-engine/baremetal/start-r9700-compute.cmd) on Windows, then enter `preflight` and `compute`. If a local llama.cpp server is serving one model on port 18080, enter `infer` to check a real model response. No USB drive is required.

The combined test uses `build/standalone/r9700/EFI` plus `build/standalone/M0LOG.ON`. The older compute-only build uses `build/r9700/EFI`. Even a successful native `compute` run verifies only those two GPU programs.

#### Other AMD cards

The **Radeon RX 9070 XT** shares the R9700's [RDNA 4 architecture and `gfx1201` instruction set](https://rocm.docs.amd.com/en/latest/reference/gpu-specs.html). It has 16 GiB of VRAM. The QEMU shell uses virtual VGA and the standard EFI probe recognizes RX 9070 series devices (`1002:7550`). A synthetic 16 GiB discovery test passed. Physical RX 9070 XT operation remains unverified.

The HIP test currently selects the R9700 by name. The standalone compute experiment requires an R9700 PCI ID and a 32 GiB VRAM layout. For hosted inference on an RX 9070 XT, try [Vulkan](variants/portable/README.md) with a smaller model or CPU offload. The QEMU `infer` command can query a running local llama.cpp server independently of the HIP test.

### 1. AMD GPU Port & Multi-Variant Runtime
- **AMD-Priority GPU Host ([`variants/portable/`](variants/portable/README.md)):** One-command Windows (`deploy.ps1`) and Linux (`deploy.sh`) deployment on **AMD GPUs — including RDNA 4 (`gfx1201`, Radeon AI PRO R9700), RDNA 3 (`gfx1100`), RDNA 2 (`gfx1032`), and CDNA** — alongside NVIDIA CUDA 13.5 and universal Vulkan, with automatic ROCm→Vulkan and CUDA→Vulkan fallback.
- **Automated Hardware & GGUF Pipeline:** Includes live GPU/RAM probing ([`probe_gpu.py`](variants/portable/probe_gpu.py)), `<5 ms` binary GGUF header inspection ([`resolve_model.py`](variants/portable/resolve_model.py)), automatic PLE CPU offload (`-ot per_layer_token_embd=CPU --lazy-mode on`), MTP speculative decoding (`--spec-type draft-mtp --spec-draft-n-max 2`), automatic hybrid VRAM+RAM MoE sizing (`--n-cpu-moe` / `-fit on`), multi-arch ROCm 10 setup ([`setup-rocm.ps1`](variants/portable/setup-rocm.ps1)), custom local Vulkan `0da2b84` builder with Qwen4 top-k row Flash Attention ([`build-vulkan-qwen4.ps1`](variants/portable/build-vulkan-qwen4.ps1)), Windows logon autostart ([`install-windows-logon.ps1`](variants/portable/install-windows-logon.ps1)), and headless Linux `systemd` / Docker Compose appliance profiles ([`variants/appliance/`](variants/appliance/README.md)).
- **AMD model inference** uses hosted Vulkan or ROCm for Qwen4. The [Linux KFD engine](00-engine/kernels/gfx1201/README.md) runs dense Qwen3 separately. For the standalone console, [build the AMD UEFI image](00-engine/baremetal/drivers/amd_rdna4/README.md).
- **Portable Split-Pane Self-Evolving OS Shell ([`variants/os-shell/`](variants/os-shell/README.md)):** Zero-dependency Python 3 stdlib web OS bringing the `llm.asm` experience — left chat (`[THINK]`, `/effort`, `/theme`) + right pane (`F1` live `nvtop` GPU HUD + sparkline, `F2` 16-slot App Launcher, `F3` CSP-sandboxed live HTML5/Canvas hot-reload) and native agent tools (`inspect_os`, `set_theme`, `app_write`/`app_read`/`app_list`/`app_run`) — to any AMD/NVIDIA GPU or Raspberry Pi.

### 2. Raspberry Pi & Small-Device Deployments ([`variants/rpi-appliance/`](variants/rpi-appliance/README.md))
- **Mode 3A · Pi Thin-OS Kiosk (Recommended):** Zero-install terminal streaming TUI ([`pi_client.py`](variants/portable/pi_client.py)) or full Split-Pane Web OS with `systemd` autostart ([`install-rpi-thin-os.sh`](variants/rpi-appliance/install-rpi-thin-os.sh)) and fullscreen kiosk ([`kiosk-autostart.sh`](variants/rpi-appliance/kiosk-autostart.sh)), keeping a Raspberry Pi 4/5 silent at ~5W while streaming **`127–140.5 tok/s`** from a LAN AMD/NVIDIA GPU host.
- **Mode 3B · Multi-GPU `ggml-rpc` LAN Cluster:** Expose multiple AMD/NVIDIA GPU workers ([`start-gpu-worker.ps1`](variants/rpi-appliance/start-gpu-worker.ps1) / [`start-gpu-worker.sh`](variants/rpi-appliance/start-gpu-worker.sh)) to a Raspberry Pi / coordinator ([`start-rpc-coordinator.sh`](variants/rpi-appliance/start-rpc-coordinator.sh)) to pool VRAM across LAN for 125B–320B+ models.
- **Mode 3C · Guarded Offline Pi Script ([`deploy-rpi-local.sh`](variants/rpi-appliance/deploy-rpi-local.sh)):** Refuses silent fallback to undersized local models and directs users to the Thin-OS + LAN GPU host workflow.

### 3. Updated December 2026 Multi-Model Catalog & Verified AMD R9700 Benchmarks
Live-verified on **AMD Radeon AI PRO R9700 (`gfx1201`, 32 GiB VRAM, ReBAR) + 96 GiB RAM (Threadripper PRO 3955WX)** via `llama-vulkan-qwen4` (`0da2b84`):

| Model (Live Verified) | Total / Active Params | Arch | Quant & Size | Placement | `llama-bench` (`pp512` / `tg128`) | Live Streaming Decode | Notes |
|---|---|---|---|---|---:|---:|---|
| **`Qwen4-35B-A3B`** *(default)* | `56.4B / 3B` | `qwen4exp` | `UD-Q5_K_XL` (`40.23 GiB`) | 100% GPU active + PLE in RAM | `2,379` / `104.0` (`4K: 2,919 / 87.3`) | **`127–140.5 tok/s`** *(warm MTP)* | **6.2x** 4K prefill vs `b13302` |
| **`NVIDIA-Nemotron-3.5-Bolt-74B-A9B`** | `74.0B / 9B` | `nemotron_h_moe` | `UD-Q2_K_XL` (`26.78 GiB`) | **100% in 32 GiB VRAM** | `1,360.13` / `68.66` | **`54.61 tok/s`** *(256 tok)* | 2x MoE params inside Qwen4 VRAM |
| **`Qwen3.8-Flash-Next`** | `176.9B / 6B` | `qwen4exp` | `UD-Q2_K_XL` (`74.12 GiB`) | Hybrid (`--n-cpu-moe 24` + lazy PLE) | Hybrid (`27.64 GiB` RAM) | **`13.10 tok/s`** *(TTFT `1.05s`)* | Stronger than Qwen4 (`AA ~28` vs `~25`, BenchLM `59.7` vs `57.7`) |

**Expanded 5-Tier Model Presets ([`fetch_model.py --list`](variants/portable/fetch_model.py) · [`variants/MODELS.md`](variants/MODELS.md)):**
- **Tier 1 · Qwen4 All-VRAM / Hybrid:** `qwen4-32gb` (`UD-Q5_K_XL`), `qwen4-24gb` (`UD-IQ4_XS`), `qwen4-16gb` (`UD-Q3_K_XL`), `qwen4-quality` (`UD-Q6_K_XL`).
- **Tier 2 · Stronger Hybrid Flagships (`32G` VRAM + `96G` RAM):** `qwen38-flash-next` (`176.9B / 6B`), `qwen38-flash-next-iq4`, `glm53-flash` (`320.8B / 18B`, MIT, DeepSWE `63.4`), `glm53-flash-q2xl`.
- **Tier 3 · Larger MoE Models (`27–60 GiB`):** `nemotron-74b-vram`, `nemotron-74b-q4`, `qwen35-122b-vram` (`122.1B / 10B`), `qwen35-122b-iq4`, `nemotron-120b` (`120B / 12B`).
- **Tier 4 · 100%-VRAM Dense Alternatives:** `qwen38-27b` (`27.3B`, `23.6 GiB`), `gemma4-31b` (`30.7B`, `25.6 GiB`).
- **Tier 5 · Multi-Node `ggml-rpc` Cluster Titans (`--force`):** `minimax-m3` (`125.6 GiB`, AA `44.4`), `deepseek-v41-flash` (`279.8 GiB`, 552B MoE), `kimi-k31-pro` (`500+ GiB`, 2.8T).

**Full Documentation & Reports:** [`variants/README.md`](variants/README.md) · [`variants/MODELS.md`](variants/MODELS.md) · [`variants/BAREMETAL.md`](variants/BAREMETAL.md) · [`variants/portable/BENCHMARKS.md`](variants/portable/BENCHMARKS.md) · [`TEST_REPORT.md`](TEST_REPORT.md) ([PDF](TEST_REPORT.pdf)) · [`NEXT_STEPS.md`](NEXT_STEPS.md)

---

## Beyond the OS: Self-Evolving Bare-Metal AI

Modern AI stacks pull in gigabytes of Linux, Python, PyTorch, CUDA runtime, and kernel drivers before generating a single token. **`llm.asm`** replaces the entire stack with bare metal: a UEFI Ring-0 executable in x86-64 assembly that brings up the GPU from cold silicon, runs a **35B Mixture-of-Experts model** locally, and lets the model modify the live OS and build native apps while you use it.

<table>
<tr>
<td width="50%" valign="top">

### Zero Stack, Cold Silicon to Tokens
- **No Linux, No CUDA, No `nvidia.ko`, No `libc`:** Pure UEFI x86-64 Ring-0 bootloader ([`loader.asm`](00-engine/baremetal/loader.asm)) initializes private page tables, PCIe BAR0, VBIOS `FWSEC-FRTS`, SEC2, R610 GSP-RM firmware, Ampere `GMMU v2`, and `0xC7C0` Compute / `0xC7B5` DMA channels.
- **Hand-Assembled `SM86` SASS:** `26,641` custom 128-bit Ampere SASS instruction slots with **`0` scheduler violations** across DP4A quantized GEMV, HMMA/IMMA Tensor Core prefill, Gated DeltaNet recurrence, split-K attention, and MoE kernels ([`qwen35-moe/`](00-engine/kernels/sm86/qwen35-moe/)).
- **`64K` Context in `22 GB` VRAM:** Streams **`Qwen4-35B-A3B`** (`UD-IQ4_XS` + `11 GiB` PLE N-gram table via `EFI_BLOCK_IO_PROTOCOL`, MTP `blk.40`, 4-stream Hyper-Connections) with a **`65,536`-token FP16 KV cache** inside **`22,398 / 24,576 MiB`** on a single `RTX 3090`.

</td>
<td width="50%" valign="top">

### Self-Evolving Ring-0 OS & Agent Harness
- **Built-In Tiny C Compiler & RAM-FS:** Compiles a Standard-C subset (`<os.h>` canvas API) in `<1 ms` directly in Ring-0 RAM into bounds-checked 8-byte bytecode inside a `32 KiB` code / `32 KiB` data sandbox (`500,000`-step guard, [`tiny_c.inc`](00-engine/baremetal/os/tiny_c.inc)).
- **Atomic In-Place Hot-Reload:** The model calls `app_write`, `app_read`, `app_list`, and `app_run` across 16 RAM-FS slots ([`app_fs.inc`](00-engine/baremetal/os/app_fs.inc)). Compile errors never crash or overwrite a running app, while valid builds hot-reload live into the right pane.
- **Non-Blocking Split-Pane UI (~22 Hz Live Loop):** Left pane holds persistent chat; right pane hosts the `nvtop` GPU HUD (`F1`), RAM-FS App Launcher (`F2`), or running C/Web apps (`F3`, `464x664`). [`wm_bg_pump`](00-engine/baremetal/os/wm_split.inc) ticks active apps at **~22 Hz** and dispatches keys **while Qwen4 generates tokens**.
- **Live Themes, Reasoning & Ring-0 `:8080` API:** `set_theme` repaints `1280x800` in `<2 ms`; `/effort off|low|high|xhigh` switches visible `[THINK]` reasoning **without wiping KV cache**; the pure-NASM TCP/IPv4 stack serves an OpenAI HTTP/SSE API + editable Web UI on `:8080`.

</td>
</tr>
</table>

<table>
<tr>
<td align="center" width="50%">
<img src="assets/llm-asm-qwen4-cube3d.png" alt="Live 3D wireframe and golden inner cube hot-reloaded in Ring-0 by Qwen4-35B-A3B" width="440" />
<br />
<sub>Live 3D wireframe + golden inner cube hot-reloaded in Ring-0 at <b>138.8 tok/s</b> (<code>9.4K</code> ctx)</sub>
</td>
<td align="center" width="50%">
<img src="assets/llm-asm-qwen4-arkanoid.png" alt="Live 3-ball neon Arkanoid with dual lasers compiled by Tiny C in Ring-0" width="440" />
<br />
<sub>Live 3-ball neon Arkanoid with dual lasers compiled by Tiny C at <b>143.2 tok/s</b> (<code>6.5K</code> ctx)</sub>
</td>
</tr>
</table>

---

## Verified Bare-Metal Performance

All numbers below were measured on a single **NVIDIA RTX 3090 (24 GB GDDR6X)** with zero Linux kernel, zero `nvidia.ko`, and zero CUDA runtime underneath (plus Linux static ELF comparison runs where noted):

### Flagship: `Qwen4-35B-A3B` (`UD-IQ4_XS` + 11 GiB PLE, MTP `blk.40`, `64K` FP16 KV)

| Metric | Measured Result | Notes |
|---|---:|---|
| **VRAM Footprint (`64K` FP16 KV)** | **`22,398 / 24,576 MiB`** | `22 GB` total on 1x RTX 3090 (`65,536` context window + weights + buffers) |
| **Short-Context Decode** | **`145–150 tok/s`** | Peak **`153.5 tok/s`** bare-metal decode (MTP `K=1`) |
| **Long-Context Decode (`12.2K` ctx)** | **`134.8 tok/s`** | `121.7 tok/s` at `11.3K` ctx (up from `79.8 tok/s` at `10.1K` after batched split-K + batch-2 GEMV/HMMA) |
| **Prompt Prefill (`pp512`)** | **`3,093 tok/s`** | HMMA Tensor Core prefill (`Q5_K`, `Q6_K`, `BF16`, grouped `IQ4_XS`/`Q5_K` MoE) |
| **Custom SM86 SASS Audit** | **`26,641` slots · `0` violations** | Hand-assembled 128-bit Ampere machine code, verified by [`sass-toolchain`](00-engine/tools/sass-toolchain/) |

### Additional Verified `00-engine` GPU Workloads (RTX 3090)

| Mode | Model | Quant | Context | Prefill | Decode | vs `llama.cpp` CUDA |
|---|---|---|---:|---:|---:|---:|
| **Bare-Metal UEFI** | `Qwen3.5-35B-A3B` | `Q4_K_M` (`20.5 GiB`) | **65,536** (FP16 KV) | — | **194–226 tok/s** | Zero Linux / zero `nvidia.ko` |
| **Bare-Metal UEFI** | `Qwen3-0.6B` | `Q8_0` | 4,096 | — | **711.3 tok/s** | Zero Linux / zero `nvidia.ko` |
| **Linux Static ELF** | `Qwen3.5-35B-A3B` | `Q4_K_M` | **65,536** (FP16 KV) | **5,609.5 tok/s** (`pp512`) | **224.55 tok/s** (`tg64`) | **`+46.3%`** decode / **`+9.8%`** prefill |
| **Linux Static ELF** | `Qwen3.5-0.8B` | `Q8_0` | 8,192+ | **28,935.6 tok/s** (`pp512`) | **696.83 tok/s** (`tg64`) | **`+66.8%`** decode |

---

## Boot-to-GPU-to-App Architecture

```mermaid
flowchart LR
    UEFI["UEFI Ring-0 Boot<br/>(loader.asm + BlockIO >4 GiB)"] --> GPU["PCIe BAR0 + VBIOS FWSEC<br/>R610 GSP-RM + GMMU v2 (0xC7C0/0xC7B5)"]
    GPU --> SASS["SM86 SASS Engine<br/>(bm_qwen35 + qwen35-moe + PLE + MTP)"]
    SASS --> HAL["hal/llm_ops.inc + chat_families.inc"]
    HAL --> AGENT["Agent Harness<br/>(/effort + Tool Loop + /reset)"]
    AGENT --> TINYC["Tiny C Compiler + 16-Slot RAM-FS<br/>(tiny_c.inc + app_fs.inc)"]
    TINYC --> FB["1280x800 Split-Pane GOP FB<br/>(Chat + nvtop HUD + ~22 Hz App Canvas)"]
    HAL --> NET["Pure-ASM Ethernet / TCP/IPv4 (:8080)<br/>(OpenAI SSE + /health + /apps/* + Web UI)"]
```

<details>
<summary><b>Interactive OS Controls, Slash Commands &amp; Model Tools (Verified in <code>00-engine/baremetal/os/</code>)</b></summary>

#### Keyboard Controls (Active Even During Token Generation)
| Key | Action |
|---|---|
| `TAB` / `Ctrl+W` | Switch focus between Left Chat pane and Right Pane |
| `F1` | Switch Right Pane to live `nvtop` GPU HUD (temp, P-state, PCIe link, VRAM, tok/s sparkline) |
| `F2` | Switch Right Pane to RAM-FS App Launcher (`Up`/`Down` or `j`/`k` + `Enter`, or `1`–`9` to run) |
| `F3` | Switch Right Pane to active C / Web app (preloaded with built-in `sysmon` on boot) |
| `ESC` | Return focus to Left Chat pane |

#### Slash Commands
- `/effort off|low|high|xhigh` · `/think` — Set native Qwen4 reasoning effort with live violet `[THINK]` streaming **while preserving the live KV cache**
- `/reset` — Factory reset: clears KV cache, chat log, theme, RAM-FS apps, and Web UI; restores HUD, chat focus, `effort=low`, and `tools=on`
- `/clear` — Reset KV cache and clear chat log
- `/tools` · `/apps` · `/hud` · `/focus` · `/stats` · `/net` · `/help` · `/shell` · `/reboot` · `/shutdown`

#### Built-In Agent Tools (`agent_harness.inc`)
- `inspect_os()` — Live theme, GPU telemetry, IP address, active pane/app, and installed apps
- `set_theme({...})` — Instant RAM palette update (`default`, `matrix`, `doom`, `cyberpunk`, `amber`, `solar`, or custom colors)
- `app_write(name, code, lang="c"|"web", open=true)` · `app_read(name)` · `app_list()` · `app_run(name)` — Atomic Ring-0 C compile & hot-reload (`<os.h>` canvas `464x664`) or HTML/JS served at `GET /apps/<name>`
- `read_web_ui()` · `patch_web_ui(...)` — Live-edit the `:8080` Ring-0 Web Chat UI in RAM (`64 KiB` buffer)

</details>

---

## Quick Start

### 1. Build the Zero-Linux Bare-Metal AI OS (UEFI ISO for RTX 30xx / Ampere)

```bash
# Build host dependencies (no gcc, clang, libc, or CUDA toolkit needed)
sudo apt-get install nasm binutils dosfstools mtools xorriso python3

git clone https://github.com/alesha-pro/llm.asm.git && cd llm.asm

# Qwen4-35B-A3B (primary GGUF + 11 GiB PLE N-gram shard) -> bootable UEFI ISO:
make -C 00-engine/baremetal iso \
  GGUF=/path/to/Qwen4-35B-A3B-UD-IQ4_XS.gguf \
  PLE_GGUF=/path/to/Qwen4-35B-A3B-PLE.gguf \
  TARGET=nvidia-ga10x \
  ISO_OUT=llm-asm-qwen4.iso

# Single-GGUF models (e.g. Qwen3.5-35B-A3B):
make -C 00-engine iso MODEL=/path/to/Qwen3.5-35B-A3B-Q4_K_M.gguf TARGET=nvidia-ga10x OUT=llm-asm-35b.iso
```

Write the resulting ISO to a USB drive or attach it as a UEFI CD-ROM (`q35`, `OVMF`, VFIO GPU passthrough, system RAM as in the table below, standard VGA/GOP `1280x800` + optional COM1 serial). Supported Intel `e1000`/`e1000e` NICs (`8086:100E`, `10D3`, `100F`, `1004`) and Realtek RTL8168H/RTL8111H (`10EC:8168`, MAC XID `0x541`, [PHY caveat](00-engine/README.md#option-1-build--boot-the-zero-linux-uefi-iso-any-ampere-rtx-30xx--a-series)) expose `:8080` via DHCPv4 with a `192.168.1.250/24` fallback. Protected routes require the boot bearer token; see the [LAN console and API](00-engine/baremetal/README.md#lan-console-and-api).

**System RAM (bare metal and VMs).** The loader copies the whole GGUF, and the PLE shard if there is one, from the boot drive into system RAM before it starts the GPU, and they stay there. The `22 GB` VRAM figure does not include the PLE N-gram table: the engine reads it from system RAM.

| Model | Files held in RAM | Usable system RAM needed |
|---|---|---|
| `Qwen3.5` single GGUF (e.g. `35B-A3B` `Q4_K_M`, 20.5 GiB) | the GGUF, in one contiguous block | GGUF size + about 0.5 GiB (a 32 GB machine is fine for `35B-A3B`) |
| `Qwen4-35B-A3B` `UD-IQ4_XS` + PLE | 19.1 GiB GGUF (one contiguous block) + 10.7 GiB PLE shard | about 30.4 GiB (31,100 MiB): a 32 GB machine fits if its firmware leaves that much free; 48 GB is the safe choice |

The PLE shard does not need one free block: when none is big enough, the loader takes it in pieces and maps them as one range. If the RAM is not there, the loader stops within seconds, before the long model read, and prints how much it needs and how much it found. (Checked in QEMU/OVMF: Qwen4 boots with 31,100 MiB of guest RAM, with the PLE shard in 9 pieces, and stops with the message at 31,000 MiB.)

### 2. Build Static Linux GPU Binaries (Zero `libc`, Zero `libcuda.so`)

```bash
cd 00-engine
make                   # Builds asm-llm-gpu, qwen35, multi-arch, asm-llm-server, llm-asm, asm-llm-gpu-os, BOOTX64.EFI
make verify-static     # Verifies 0 dynamic libs, 0 libc, non-executable RW stack
make test-cpu          # Runs HTTP server, CLI, and scheduler CPU test suites

./bin/llm-asm serve /path/to/model.gguf -- --port 8080
```

For **AMD Radeon AI PRO R9700** (RDNA 4, `gfx1201`), run `make -C kernels/gfx1201` from `00-engine/`. The standalone `asm-llm-rdna4` engine runs dense Qwen3 GGUF models on one GPU via Linux KFD. See the [R9700 guide](00-engine/kernels/gfx1201/README.md) for GPU selection, inference commands and verification.

### 3. Build Core Pure-ASM CPU, Bare-Metal CPU OS & Trainer Phases (`01`–`03`)

```bash
make all               # Builds Phase 1 (asm-llm, test_math), Phase 2 (asm-llm-os.elf), Phase 3 (asm-gpt-train)
```

### 4. Deploy on AMD GPUs, Raspberry Pi & Multi-Model Suite (`variants/`)

```powershell
# Windows (AMD RDNA 4/3/2 Vulkan or ROCm 10, NVIDIA CUDA) — GPU server (:8080) + Portable OS UI (:8088)
.\variants\portable\deploy.ps1 -WithOsUi

# Browse and fetch models from the December 2026 5-tier catalog
python variants/portable/fetch_model.py --list
.\variants\portable\deploy.ps1 -Model models\Qwen3.8-Flash-Next\UD-Q2_K_XL\Qwen3.8-Flash-Next-UD-Q2_K_XL-00001-of-00004.gguf -WithOsUi
```

```bash
# Linux (AMD Vulkan/ROCm, NVIDIA CUDA) or Headless Appliance
./variants/portable/deploy.sh --with-os-ui
docker compose -f variants/appliance/docker-compose.yml --profile amd-rocm up -d

# Raspberry Pi Thin-OS Client / Kiosk pointing at your LAN AMD/NVIDIA GPU host
python3 variants/portable/pi_client.py --host <gpu-box-ip> --port 8080
sudo ./variants/rpi-appliance/install-rpi-thin-os.sh --backend http://<gpu-box-ip>:8080
```

---

## What Else Is in This Repo

Beyond the flagship bare-metal GPU OS, `llm.asm` spans seven zero-bloat low-level AI systems across bare metal, Ring `-1` hypervisors, Linux `6.12` eBPF, and pure x86-64 assembly:

| Module | What It Is | Stack & Size | Verified Highlights |
|---|---|---:|---|
| [`00-engine/`](00-engine/) | **Bare-Metal GPU OS & Static GPU Engines** | Pure x86-64 NASM + SM86/SM89 SASS & AMD `gfx1032`/`gfx1100`/`gfx1201` | Flagship UEFI AI OS (`Qwen4-35B-A3B` & `Qwen3.5-35B-A3B`), static Linux `/dev/nvidia*` & `/dev/kfd` engines, `llm-asm` CLI, epoll HTTP/SSE server, paged/radix scheduler, [`sass-toolchain`](00-engine/tools/sass-toolchain/), Ada [`SM89`](00-engine/PORTING_SM89.md), and AMD RDNA 4 [`gfx1201` target/porting docs](00-engine/kernels/gfx1201/README.md) ([`amd-rdna4.mk`](00-engine/targets/amd-rdna4.mk)) |
| [`variants/`](variants/) | **Multi-Variant AMD / NVIDIA / Raspberry Pi Suite & OS Shell** | PowerShell, Bash, Python 3 stdlib, Docker/`systemd` | **By Fabrizio Esposito ([@ginxy](https://github.com/ginxy)):** AMD RDNA 4 (`gfx1201`) / Vulkan / ROCm 10 & NVIDIA auto-deploy ([`portable/`](variants/portable/README.md)), zero-dependency Split-Pane OS Shell ([`os-shell/`](variants/os-shell/README.md)), Raspberry Pi Thin-OS Kiosk & `ggml-rpc` cluster ([`rpi-appliance/`](variants/rpi-appliance/README.md)), and headless Linux appliance ([`appliance/`](variants/appliance/README.md)) |
| [`variants/MODELS.md`](variants/MODELS.md) & [`TEST_REPORT.md`](TEST_REPORT.md) | **December 2026 Multi-Model Catalog, Bare-Metal Guide & Test Report** | Markdown + PDF engineering report | 5-tier model catalog (`27B` dense to `320.8B` hybrid / `2.8T` RPC), live R9700 benchmarks ([`BENCHMARKS.md`](variants/portable/BENCHMARKS.md)), 3-path bare-metal/appliance guide ([`BAREMETAL.md`](variants/BAREMETAL.md)), [`TEST_REPORT.pdf`](TEST_REPORT.pdf), and [`NEXT_STEPS.md`](NEXT_STEPS.md) |
| [`01-qwen3-inference/`](01-qwen3-inference/) | **Qwen3-0.6B Linux CPU Engine** | **33.2 KB** (`33,248 B`) pure x86-64 NASM | `126.8 tok/s` peak on EPYC 7642 (`40T`), **`+18%..+36%` vs `llama.cpp` CPU**, `64/64` PyTorch greedy parity, supports `.asmbin` v1/v2 (`Q8_0`) & v4 (`Q4_0`/`Q4_K`), optional `AVX1=1` / `SSE2=1` fallbacks |
| [`02-baremetal-os/`](02-baremetal-os/) | **Bootable SMP CPU Bare-Metal OS** | **50 KB** (`50,668 B`) pure x86-64 NASM | `74–94 ms` cold boot, `134.9 tok/s` KVM (`16` vCPUs), Proxmox `0 GB` disk (`55.4 tok/s`), built-in [`usb2ps2.asm`](shared/usb/usb2ps2.asm) xHCI USB driver, `SSE2=1` / `AVX1=1` / `CHAT_SESSIONS=1..4` builds, `os-qwen35` for Qwen3.5-2B |
| [`03-minigpt-train/`](03-minigpt-train/) | **From-Scratch Mini-GPT Trainer + TUI** | **33.9 KB** (`33,872 B`) pure x86-64 NASM | `27,662 tok/s` training (`24T` EPYC 7642), `1.0000000000` gradient cosine across all 21 tensors vs PyTorch CPU, live `80x24` UTF-8 Braille TUI |
| [`04-ring1-kernel-surgeon/`](04-ring1-kernel-surgeon/) | **Ring `-1` AMD SVM Kernel Surgeon** | **75.4 KB** (`75,424 B`) NASM + freestanding zero-libc C | Type-1 hypervisor running `MiniCPM5-2B` across 24 NPT-isolated LAPIC cores to live-patch Linux Ring-0 `#PF`/`#DE`/`#UD` faults (`97.54%` pass@1, `0%` dangerous) |
| [`05-ebpf-jev/`](05-ebpf-jev/) | **Linux `6.12` eBPF LSM Recurrent Guard** | **21.3 KB** (`21,280 B`) INT8 RNN in eBPF C | `5.65 µs` median hook latency, `0` floats, `21,457` verified insns, `500/500` `0-LSB` parity, `h[32]` across `fork`/`exec`, atomic weight hot-swap |
| [`06-zero-app-os/`](06-zero-app-os/) | **Zero-App Ephemeral CPU OS** | **116 KB** (`119,256 B`, `19,363` lines NASM) | `0` preinstalled apps, `0` C, `0 GB` disk: `MiniCPM5-2B` generates x86-64 games (`uasm.asm`) into a Ring-3 `W^X/NX` sandbox + Ring-0 `#PF`/`#UD` self-healing ([ISO & weights](https://huggingface.co/alesha-pro/I-Deleted-Linux-ZeroApp-2B)) |
| [`shared/`](shared/) | **Shared x86-64 Assembly Core** | `12,323` lines across 14 NASM files | Reusable `math.asm`, `matmul.asm`, `matmul_sse2.asm`, `transformer.asm`, `tokenizer.asm`, `pretok.asm`, `threads.asm`, `usb2ps2.asm`, `ctxshift.asm`, and `syscalls.asm` |
| [`scripts/`](scripts/) & [`tests/`](tests/) | **Tooling, Exporters & QA Harnesses** | Python + Shell + C++ reference | `.asmbin` exporters, ISO/UEFI image builders, ISA profile checks (`check_isa.py`), differential parity & benchmark suites |

<details>
<summary><b>CPU Benchmarks, Bare-Metal CPU OS Screenshots, Braille TUI &amp; Build Quick Reference</b></summary>

#### `Qwen3-0.6B Q8_0` CPU Decode (AMD EPYC 7642, CPU-only, `.asmbin` v2 `613.66 MiB`, `pp34 / tg64`, 3-run avg)
| Threads | `llm.asm` (`FAST_Q8=0`) | `llama.cpp` (`Q8_0`) | **`llm.asm` (`FAST_Q8=1`)** | **vs `llama.cpp`** | **Bare-Metal OS KVM** |
|---:|---:|---:|---:|---:|---:|
| **1** | 7.18 tok/s | 16.63 tok/s | **20.70 tok/s** | **1.24x (+24.5%)** | **23.67 tok/s** |
| **4** | 28.12 tok/s | 51.08 tok/s | **69.24 tok/s** | **1.36x (+35.6%)** | **78.89 tok/s** |
| **8** | 53.09 tok/s | 80.79 tok/s | **103.64 tok/s** | **1.28x (+28.3%)** | **118.08 tok/s** |
| **16** | 77.50 tok/s | 103.03 tok/s | **121.86 tok/s** | **1.18x (+18.3%)** | **134.94 tok/s** |
| **40** | 98.50 tok/s | 105.08 tok/s | **125.86 tok/s** *(peak 126.81)* | **1.20x (+19.8%)** | — |

#### Phase 2 Bare-Metal CPU OS Captures
<table>
<tr>
<td align="center" width="50%">
<img src="assets/baremetal-vga.png" alt="Bare-Metal Qwen3-0.6B OS VGA Console" width="480" />
<br />
<sub><b>Phase 2:</b> QEMU KVM · AMD EPYC 7642 (16 vCPUs)</sub>
</td>
<td align="center" width="50%">
<img src="assets/proxmox-vm250-vga.png" alt="Proxmox VE VM 0 GB Disk Intel Xeon VGA Console" width="480" />
<br />
<sub><b>Phase 2:</b> Proxmox VE · Intel Xeon E5-2670 v3 (0 GB Disk)</sub>
</td>
</tr>
</table>

#### Phase 3 Live `80x24` UTF-8 Braille TUI (`build/asm-gpt-train`, Pure Assembly)
```text
╭──────────────────────────────────────────────────────────────────────────────╮
│ asm-gpt-train │ 100% Pure x86-64 Assembly (Zero libc, AVX2+FMA)              │
│ L=6 D=192 H=6 FF=512 V=65 │ params=2681664 │ B=16 T=128 │ threads=20         │
├──────────────────────────────────────────────────────────────────────────────┤
│ Loss Curve (0..400)    ⣿⣿⣿ train   ◆ val    best_val=1.8399                  │
│ 4.34 ┤◆   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·  │
│      │⡇                                                                      │
│ 3.61 ┤⢱   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·  │
│      │ ⢱                                                                     │
│ 2.87 ┤· ⠣⣀·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·  │
│      │    ⠑⠢⠤⣀◆                                                              │
│ 2.14 ┤·   ·   ·⠉⠉⠑⠒⠒⠢⠤⠤◆⠤⣀⣀⣀⡀⣀⣀◆  ·   · ◆ ·   ·   ·   ·   ·   ·   ·   ·   ·  │
│      │                      ⠈  ⠉⠉⠉⠊⠉⠊⠒⠊⠒⠊⠒⠔⠒⠢⠤⠤⠔⠢◆⠤⠤⠤⢄⣀⣀⢄◆⣀⣀⣀⣀⡀⣀⣀⢀◆⡀ ⡀⢀   ⣀◆ │
│ 1.40 ┤·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ·   ⠈  ⠁⠁⠈⠉⠈⠁⠉⠉⠉·⠈ │
│      └step 0 ───────────────────────── 200 ────────────────────────── 400    │
├──────────────────────────────────────────────────────────────────────────────┤
│ Step 400/400 [████████████████████████████] 100% │ elapsed 35.2s             │
│ loss=1.6604  val=1.8399  best=1.8399  gnorm=0.53  lr=0.000200  25470 tok/s   │
╰──────────────────────────────────────────────────────────────────────────────╯
```

#### Quick Per-Phase Commands
- **01 · Qwen3 CPU Inference:** `python3 scripts/export_weights.py --model-dir models/qwen3-0.6b-bf16 --out models/qwen3-0.6b-q8_0.asmbin --scale-dtype fp16 && ./build/asm-llm -m models/qwen3-0.6b-q8_0.asmbin --chat -t 16` → [01-qwen3-inference/README.md](01-qwen3-inference/README.md)
- **02 · Bare-Metal CPU OS:** `make os-run MODEL=models/qwen3-0.6b-q8_0.asmbin SMP=16` (`make os-iso` for hybrid BIOS+UEFI USB ISO; `make os-qwen35` for Qwen3.5-2B; `make BUILD=build-sse2 SSE2=1 os` for SSE2 baseline) → [02-baremetal-os/README.md](02-baremetal-os/README.md)
- **03 · Mini-GPT Trainer:** `./build/asm-gpt-train --data data/tinyshakespeare.txt --steps 400 --seq 128 -t 16 --save checkpoints/shakespeare.ckpt` → [03-minigpt-train/README.md](03-minigpt-train/README.md)
- **04 · Ring `-1` Kernel Surgeon:** `cd 04-ring1-kernel-surgeon && make hv && python3 verifier/kvm_verifier.py --selftest` → [04-ring1-kernel-surgeon/README.md](04-ring1-kernel-surgeon/README.md)
- **05 · Linux `6.12` eBPF LSM:** `cd 05-ebpf-jev && bash testbed/build.sh && testbed/run_vm.sh verify` → [05-ebpf-jev/README.md](05-ebpf-jev/README.md)
- **06 · Zero-App Ephemeral OS:** `cd 06-zero-app-os && make && make iso` → [06-zero-app-os/README.md](06-zero-app-os/README.md)

</details>

---

## Ecosystem

**Built on `llm.asm`:**
- [`ringzero`](https://github.com/tcsenpai/ringzero) — Rust `no_std` Limine OS running the `llm.asm` engine in ring 0.
- [`jpr5/llm.asm`](https://github.com/jpr5/llm.asm) — AArch64 Linux port of Phase 01 in pure A64 assembly (AWS Graviton, Apple silicon), byte-identical to the x86 engine in its exact mode, plus an HTTP front end and amd64/arm64 container images.
- [`sapotero/llm.asm-macos`](https://github.com/sapotero/llm.asm-macos) — native macOS (Apple silicon) port of Phase 01 in AArch64 assembly.
- [`sidx04/llm.asm` (`riscv` branch)](https://github.com/sidx04/llm.asm/tree/riscv) — RISC-V (RV64GC, LP64D) Linux port of Phase 01 in pure riscv64 assembly, built on the AArch64 port above.
- [`pochi111222/llm.asm-extended`](https://github.com/pochi111222/llm.asm-extended) — UEFI-native bare-metal OS based on `llm.asm`, with 64-bit memory management above 4 GiB and 1-4 core inference.
- [`ginxy/llm.asm` (`amd-rdna4-multi-variant`)](https://github.com/ginxy/llm.asm/tree/amd-rdna4-multi-variant) — by **Fabrizio Esposito ([@ginxy](https://github.com/ginxy))**: AMD GPU port (RDNA 4 `gfx1201` Radeon AI PRO R9700, Vulkan & ROCm 10, plus NVIDIA CUDA), Raspberry Pi Thin-OS Kiosk & multi-GPU `ggml-rpc` cluster deployments, zero-dependency Portable Split-Pane OS Shell, headless Linux/Docker appliance, and expanded December 2026 multi-model catalog.

Want to port `llm.asm` to a new GPU? Start with the [GPU porting guide](00-engine/PORTING_GPU.md). For examples of working Linux ports, see [NVIDIA Ada (`sm89`)](00-engine/PORTING_SM89.md) and [AMD RDNA 4 on Radeon AI PRO R9700 (`gfx1201`)](00-engine/kernels/gfx1201/README.md#how-the-port-works).

Building an external port, language binding, or downstream OS? Host it in your own repository and open an issue or PR with a link to list it here.

## Contributing

We keep `main` strictly focused on zero-bloat x86-64 assembly, hand-assembled GPU SASS, bare-metal OSes, hypervisors, and in-kernel ML with hard numerical verification. Read [`CONTRIBUTING.md`](CONTRIBUTING.md) before opening a PR.

**Fork Contributions:** The AMD GPU port (`gfx1201` RDNA 4 / Vulkan / ROCm 10), Raspberry Pi Thin-OS & `ggml-rpc` cluster deployments, Portable Split-Pane OS Shell, headless Linux/Docker appliance, and expanded December 2026 multi-model catalog in this branch are authored by **Fabrizio Esposito ([@ginxy](https://github.com/ginxy))**, built on top of upstream [`alesha-pro/llm.asm`](https://github.com/alesha-pro/llm.asm).

**License:** [PolyForm Noncommercial License 1.0.0](LICENSE) *(fork contributions by [@ginxy](https://github.com/ginxy)); upstream [`alesha-pro/llm.asm`](https://github.com/alesha-pro/llm.asm) portions under [MIT](LICENSE-UPSTREAM-MIT)*

---

## Star History

[![Star History Chart](https://api.star-history.com/svg?repos=alesha-pro/llm.asm&type=Date)](https://star-history.com/#alesha-pro/llm.asm&Date)
