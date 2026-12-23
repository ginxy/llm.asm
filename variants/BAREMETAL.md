# Creating a Bare-Metal or Linux-Static `llm.asm` Machine

For an **AMD USB diagnostic boot**, see the [standalone CPU model](../00-engine/baremetal/standalone/README.md) and [R9700 test procedure](../R9700_USB_BOOT.md). The assembly console can run a small neural model and save diagnostic output without a host server. Use a hosted path below for a large chat model on Radeon.

`llm.asm` has **three distinct low-overhead machine architectures**. Pick the one that matches your GPU hardware and target model:

| Path | What Runs Under the Hood | Supported GPUs | Supported Models | Best For |
|---|---|---|---|---|
| **Path 1 · Headless Minimal Linux GPU Appliance** | Minimal Linux kernel + `amdgpu` (Vulkan/ROCm) or NVIDIA driver + native `llama.cpp` + `systemd` (no desktop, no Docker required) | **Any AMD (RDNA 4 `gfx1201` R9700, RDNA 3, RDNA 2)** & **Any NVIDIA** | **`Qwen4-35B-A3B`, `Qwen3.8-Flash-Next` (176B), `GLM-5.3-Flash` (320B), `Nemotron-74B`, `Qwen3.5-122B`, `Qwen3.8-27B`, `Gemma-4-31B`** | **Recommended for your AMD Radeon AI PRO R9700 & any cheap AMD/NVIDIA rig** |
| **Path 2 · True Zero-`libc` Linux-Static Assembly (`00-engine/`)** | Pure x86-64 NASM static ELF (`ld -static -nostdlib`) talking directly to `/dev/kfd` (AMD) or `/dev/nvidia*` (NVIDIA) — zero `libc`, zero `libcuda.so`, zero ROCm | **AMD RDNA 2 (`gfx1032`), RDNA 3 (`gfx1100`) and RDNA 4 (`gfx1201`)** · **NVIDIA Ampere/Ada/Blackwell (`sm86`/`sm89`/`sm120`)** | AMD KFD: dense **Qwen3** (`0.6B–8B`) · NVIDIA static: **Qwen3.5-35B-A3B / Qwen3 / Llama 3** | Zero-bloat native assembly inference on Linux |
| **Path 3 · True Zero-Linux UEFI Bare-Metal OS (`BOOTX64.EFI` / `02-baremetal-os/`)** | Boots straight from UEFI firmware into Ring-0 x86-64 assembly — **zero Linux kernel, zero OS, zero drivers** | **GPU ISO:** NVIDIA Ampere (`sm86` RTX 3090) & Ada (`sm89` RTX 4090) · **CPU ISO:** **Any x86-64 PC** | GPU ISO: **`Qwen4-35B-A3B` (`UD-IQ4_XS` + PLE)** & `Qwen3.5-35B-A3B` · CPU ISO: `Qwen3-0.6B` / `Qwen3.5-2B` | True zero-OS bare-metal boot from USB or Proxmox/QEMU VFIO |

> **AMD Ring-0 boot** is available for Radeon AI PRO R9700 and RX 9070 series. The [Navi 48 build and test guide](../00-engine/baremetal/drivers/amd_rdna4/README.md) covers the standalone EFI, ISO and removable image. The console and discovery path work under emulation. GPU compute initialization is still pending. For AMD model inference use Path 1 or Windows `deploy.ps1`.

---

## Path 1: Headless Minimal Linux GPU Appliance (AMD Priority + NVIDIA)

Turns a blank PC with any AMD or NVIDIA GPU into a dedicated, zero-desktop AI server booting straight into the OpenAI API (`:8080`) + Portable `llm.asm` Split-Pane OS UI (`:8088`).

### Step 1 — Install Minimal Linux (No Desktop)
1. Flash **Ubuntu Server 24.04+ LTS** or **Debian 13 / Trixie** (minimal netinst, **uncheck** GNOME/KDE/Desktop Environment; install only **OpenSSH Server**).
2. In BIOS/UEFI on the GPU box, enable:
   - **Above 4G Decoding: Enabled**
   - **Resizable BAR (ReBAR): Enabled** (critical for fast GPU transfers)
   - **UEFI Boot Only**
3. Install minimal runtime prerequisites:
   ```bash
   sudo apt-get update
   sudo apt-get install -y git curl python3 python3-pip vulkan-tools mesa-vulkan-drivers build-essential cmake ninja-build libvulkan-dev glslc
   ```
   - **AMD GPUs:** Ensure your kernel includes `amdgpu` (Ubuntu 24.04 HWE / Linux 6.12+ for RDNA 4 `gfx1201`) and add your user to `render` and `video`:
     ```bash
     sudo usermod -aG render,video "$USER"
     # Re-login or reboot, then verify:
     vulkaninfo --summary | grep -E "deviceName|driverInfo"
     ```
     *(Optional ROCm on Linux: install `rocm-hip-runtime` so `/dev/kfd` is available if you want `--variant amd-rocm`; on RDNA 4 Vulkan decode is typically faster.)*
   - **NVIDIA GPUs:** Install the proprietary NVIDIA driver (`nvidia-driver-570+` / CUDA 13.x) and verify `nvidia-smi`.

### Step 2 — Clone, Fetch Model, and Build Native Vulkan `llama.cpp` (Qwen4 Top-K Attention)
Note: The prebuilt `llama-b13302-bin-ubuntu-*.tar.gz` tarballs are **dynamically linked** (against `libc`, `libggml-*.so`, and Vulkan/ROCm) and lack Qwen4 top-k row Flash Attention (`0da2b84+`). For maximum 4K+ context speed on Linux (6x faster 4K prefill, 2x faster 4K decode), compile `llama.cpp` directly on the appliance:

```bash
git clone https://github.com/ginxy/llm.asm.git
cd llm.asm
git checkout amd-rdna4-multi-variant

# Download your chosen flagship model (`python3 variants/portable/fetch_model.py --list`):
python3 -m pip install --break-system-packages -U huggingface_hub hf_xet
python3 variants/portable/fetch_model.py --preset qwen4-32gb
# Stronger model that still fits this PC (AA 28.5 vs Qwen4 24.7, 87 GiB):
# python3 variants/portable/fetch_model.py --preset qwen38-flash-next-iq4

# Build latest llama.cpp with Vulkan + RPC natively for your CPU/GPU:
git clone --depth 1 https://github.com/ggml-org/llama.cpp.git variants/runtime/llama.cpp-src
cmake -S variants/runtime/llama.cpp-src -B variants/runtime/llama.cpp-build -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DGGML_VULKAN=ON -DGGML_RPC=ON -DGGML_NATIVE=ON \
  -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_SERVER=ON
cmake --build variants/runtime/llama.cpp-build --parallel "$(nproc)"
mkdir -p variants/runtime/llama-linux-vulkan
cp variants/runtime/llama.cpp-build/bin/* variants/runtime/llama-linux-vulkan/
```

### Step 3 — Enable Auto-Boot Appliance (`systemd`)
```bash
sudo ./variants/appliance/setup-linux-appliance.sh --variant amd-vulkan
# Or --variant auto / --variant amd-rocm / --variant nvidia-cuda
```
Verify live boot status:
```bash
sudo systemctl status llm-asm-gpu.service
journalctl -u llm-asm-gpu.service -f
curl -s http://127.0.0.1:8080/health
```
- **API:** `http://<gpu-box-ip>:8080` (OpenAI `/v1/chat/completions`)
- **Split-Pane OS UI:** `http://<gpu-box-ip>:8088`
- **Connect a Raspberry Pi Thin-OS Kiosk:**
  ```bash
  sudo ./variants/rpi-appliance/install-rpi-thin-os.sh --backend http://<gpu-box-ip>:8080
  ```

*(Windows equivalent on your current PC: `.\variants\portable\install-windows-logon.ps1` registers a logon task so a reboot brings both `:8080` and `:8088` back automatically.)*

---

## Path 2: True Zero-`libc` Linux-Static Assembly Machine (`00-engine/`)

This builds **pure x86-64 NASM static ELF binaries** (`ld -static -nostdlib`) with **zero `libc`, zero `libcuda.so`, zero ROCm runtime, and zero C/C++** on the inference hot path.

### Prerequisites (Linux Build Host)
```bash
sudo apt-get install -y nasm binutils python3
```

### Option 2A — AMD RDNA 2 (`gfx1032`, RX 6600) or RDNA 3 (`gfx1100`, RX 7900 XTX) over Raw `/dev/kfd`
```bash
# Ensure /dev/kfd and /dev/dri/renderD* are readable by your user:
ls -l /dev/kfd /dev/dri/renderD*

# Build static zero-libc AMD engine (use gfx1032 for RDNA2 or gfx1100 for RDNA3):
make -C 00-engine/kernels/gfx1100
make -C 00-engine/kernels/gfx1100 test-hello
make -C 00-engine/kernels/gfx1100 test-gemv-k

# Run dense Qwen3 directly over raw amdkfd ioctls:
./00-engine/kernels/gfx1100/build/asm-llm-rdna3 -m /path/to/Qwen3-8B-Q4_K_M.gguf --chat
```
- Verify zero dynamic dependencies: `ldd 00-engine/kernels/gfx1100/build/asm-llm-rdna3` → `not a dynamic executable`.
For the R9700, build the [Linux gfx1201 backend](../00-engine/kernels/gfx1201/README.md) with `make -C 00-engine/kernels/gfx1201`. It supports dense Qwen3 through KFD. The RX 7900 XTX also has a dedicated [Qwen4 build](../00-engine/kernels/gfx1100/README.md).

### Option 2B — NVIDIA Ampere / Ada / Blackwell (`sm86`/`sm89`/`sm120`) over Raw `/dev/nvidia*`
```bash
cd 00-engine
make linux             # Builds static binaries into 00-engine/bin/ without BOOTX64.EFI
make verify-static     # Proves 0 dynamic libs, 0 libc, non-executable RW stack
make test-cpu          # Runs HTTP server, CLI, and scheduler CPU tests

./bin/llm-asm serve /path/to/Qwen3.5-35B-A3B-Q4_K_M.gguf -- --port 8080
```

---

## Path 3: True Zero-Linux UEFI Bare-Metal Machine (`BOOTX64.EFI` & `02-baremetal-os/`)

Boots **straight from UEFI/BIOS firmware with zero Linux kernel underneath**.

### Prerequisites (Linux Build Host)
```bash
sudo apt-get install -y nasm binutils dosfstools mtools xorriso python3
```

### Option 3A — Bare-Metal GPU AI OS ISO (NVIDIA RTX 3090 `sm86` / RTX 4090 `sm89`)
1. **Build the bootable UEFI ISO:**
   - For **`Qwen4-35B-A3B`** (primary GGUF + separate 11 GiB PLE N-gram shard):
     ```bash
     make -C 00-engine/baremetal iso \
       GGUF=/path/to/Qwen4-35B-A3B-UD-IQ4_XS.gguf \
       PLE_GGUF=/path/to/Qwen4-35B-A3B-PLE.gguf \
       TARGET=nvidia-ga10x \
       ISO_OUT=llm-asm-qwen4.iso
     ```
     *(Use `TARGET=nvidia-ad10x` for RTX 4090 / Ada.)*
   - For single-GGUF models (e.g. `Qwen3.5-35B-A3B`):
     ```bash
     make -C 00-engine iso \
       MODEL=/path/to/Qwen3.5-35B-A3B-Q4_K_M.gguf \
       TARGET=nvidia-ga10x \
       OUT=llm-asm-35b.iso
     ```
2. **Flash to USB (real bare metal):**
   - Linux: `sudo dd if=llm-asm-qwen4.iso of=/dev/sdX bs=4M status=progress conv=fsync`
   - Windows: Flash in **DD Image Mode** with Rufus.
   - BIOS/UEFI settings: **Secure Boot = Disabled**, **UEFI Boot = Enabled**, **Above 4G Decoding = Enabled**.
3. **Or boot in Proxmox / QEMU (OVMF + VFIO GPU Passthrough):**
   - Machine type: `q35`, BIOS: `OVMF (UEFI)`, RAM: `>= 1.5x` total GGUF+PLE size (`>= 48 GiB` for Qwen4), attach `llm-asm-qwen4.iso` as UEFI CD-ROM, VGA/GOP `1280x800` + optional COM1 serial, PCIe passthrough RTX 3090/4090 + Intel `e1000`/`e1000e` NIC for Ring-0 `:8080` LAN API.

### Option 3B — Bare-Metal CPU-Only Bootable OS (`02-baremetal-os/`, Any x86-64 PC!)
Works on **any x86-64 PC, mini-PC, or VM with no GPU at all** (50 KB pure NASM kernel, ~74 ms cold boot):
```bash
python3 scripts/export_weights.py --model-dir models/qwen3-0.6b-bf16 --out models/qwen3-0.6b-q8_0.asmbin --scale-dtype fp16
make os-iso MODEL=models/qwen3-0.6b-q8_0.asmbin SMP=16
# Flash build/asm-llm-os.iso to a USB drive or boot in QEMU:
make os-run MODEL=models/qwen3-0.6b-q8_0.asmbin SMP=16
```
