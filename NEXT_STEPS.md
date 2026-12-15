# Next Steps — `llm.asm` Multi-Variant AMD / NVIDIA / Raspberry Pi Suite

Everything is built, verified, and benchmarked on your **AMD Radeon AI PRO R9700** (`gfx1201`, 32 GiB VRAM) running **`Qwen4-35B-A3B` (`UD-Q5_K_XL`)** at **127–140.5 tok/s** warm decode (MTP `n-max=2`) and **2,919 tok/s** 4K-depth prefill via the local Vulkan Qwen4 build (`variants/runtime/llama-vulkan-qwen4`).

See [`variants/README.md`](variants/README.md) for the full variant selector matrix and [`variants/portable/BENCHMARKS.md`](variants/portable/BENCHMARKS.md) for full measured numbers.

---

## 1. Launch / Use Immediately on This Machine

- **Start the Split-Pane `llm.asm` OS UI (`:8088`)** against an already-running `:8080` GPU server:
  ```powershell
  .\variants\os-shell\launch-os.ps1
  ```
  Then open **`http://127.0.0.1:8088`** (`F1` live GPU HUD + sparkline, `F2` 16-slot App Launcher, `F3` live sandboxed App Canvas, `/effort off|low|high|xhigh`, `/theme cyberpunk|matrix|doom|amber|solar`).

- **Cold-start both the GPU server (`:8080`) and the OS UI (`:8088`) together:**
  ```powershell
  .\variants\portable\deploy.ps1 -WithOsUi
  ```

- **Use full 32K context** when no other GPU workload is running:
  ```powershell
  .\variants\portable\deploy.ps1 -Context 32768 -WithOsUi
  ```

- **Rebuild the custom Vulkan Qwen4 binary** if you pull a newer `llama.cpp` commit:
  ```powershell
  .\variants\portable\build-vulkan-qwen4.ps1
  ```

---

## 2. Expose on LAN & Connect a Raspberry Pi / Small Device

1. **On this AMD GPU box (bind to LAN with an API key):**
   ```powershell
   .\variants\portable\deploy.ps1 -Listen 0.0.0.0 -Port 8080 -ApiKey "change-me"
   ```
   *(If Windows Firewall prompts, allow port `8080` on your Private LAN network.)*

2. **On a Raspberry Pi / small Linux board — pick your mode ([`variants/rpi-appliance/README.md`](variants/rpi-appliance/README.md)):**
   - **Mode 3A · Terminal Streaming TUI (zero install):**
     ```bash
     python3 variants/portable/pi_client.py --host <gpu-box-ip> --port 8080 --api-key "change-me"
     ```
   - **Mode 3A · Full Split-Pane Web OS + systemd autostart + Kiosk:**
     ```bash
     sudo ./variants/rpi-appliance/install-rpi-thin-os.sh --backend http://<gpu-box-ip>:8080
     ./variants/rpi-appliance/kiosk-autostart.sh http://127.0.0.1:8088
     ```
   - **Mode 3B · Multi-GPU `ggml-rpc` LAN Cluster** (pool multiple cheap AMD/NVIDIA GPUs):
     - On each Windows GPU worker: `.\variants\rpi-appliance\start-gpu-worker.ps1 -Listen 0.0.0.0 -Port 50052`
     - On each Linux GPU worker: `./variants/rpi-appliance/start-gpu-worker.sh`
     - On the Pi / coordinator: `./variants/rpi-appliance/start-rpc-coordinator.sh --rpc <ip1>:50052,<ip2>:50052 --model /path/to/model-00001-of-*.gguf`
   - **Mode 3C · Offline Local Pi 5 Fallback:**
     ```bash
     ./variants/rpi-appliance/deploy-rpi-local.sh
     ```

---

## 3. Deploy on a Headless Linux GPU Box (Cheap AMD or NVIDIA Rig)

- **Docker Compose (single command):**
  ```bash
  # AMD ROCm (/dev/kfd + /dev/dri)
  docker compose -f variants/appliance/docker-compose.yml --profile amd-rocm up -d

  # AMD / Intel / Generic Vulkan
  docker compose -f variants/appliance/docker-compose.yml --profile amd-vulkan up -d

  # NVIDIA CUDA
  docker compose -f variants/appliance/docker-compose.yml --profile nvidia-cuda up -d
  ```
- **Bare Minimal Linux (`systemd`, no Docker):**
  ```bash
  sudo ./variants/appliance/setup-linux-appliance.sh --variant auto
  ```

---

## 4. Switch Between Installed Models & Expand Further (`variants/MODELS.md`)

Three models are already downloaded and verified live on your R9700 + 96 GB RAM:
- **`Qwen4-35B-A3B` (`UD-Q5_K_XL`, 40.2 GiB, 100% GPU active weights, `127–140.5 tok/s` warm MTP):**
  ```powershell
  .\variants\portable\deploy.ps1 -WithOsUi
  ```
- **`NVIDIA-Nemotron-3.5-Bolt-74B-A9B` (`UD-Q2_K_XL`, 26.8 GiB, 74B fitting 100% in 32 GB VRAM, `68.7` bench / `54.6 tok/s` live):**
  ```powershell
  .\variants\portable\deploy.ps1 -Model models\NVIDIA-Nemotron-3.5-Bolt-74B-A9B\NVIDIA-Nemotron-3.5-Bolt-74B-A9B-UD-Q2_K_XL.gguf -WithOsUi
  ```
- **`Qwen3.8-Flash-Next` (`UD-Q2_K_XL`, 74.1 GiB, 176.9B/6B active, STRONGER AA ~28 vs 25, hybrid `13.1 tok/s` live):**
  ```powershell
  .\variants\portable\deploy.ps1 -Model models\Qwen3.8-Flash-Next\UD-Q2_K_XL\Qwen3.8-Flash-Next-UD-Q2_K_XL-00001-of-00004.gguf -WithOsUi
  ```
- See [`variants/MODELS.md`](variants/MODELS.md) for `GLM-5.3-Flash` (`320B`), `Qwen3.5-122B-A10B`, `Qwen3.8-27B`, `Gemma-4-31B`, and multi-node cluster titans (`MiniMax-M3`, `DeepSeek-V4.1-Flash`). See [`variants/BAREMETAL.md`](variants/BAREMETAL.md) for creating a dedicated headless Linux, Linux-static assembly, or bare-metal UEFI machine, and [`TEST_REPORT.md`](TEST_REPORT.md) / [`TEST_REPORT.pdf`](TEST_REPORT.pdf) for the full test report.

---

## 5. Optional Future R&D — Native Bare-Metal / Linux-Static `gfx1201` (`00-engine/`)

If you later want to extend upstream `alesha-pro/llm.asm`'s pure-assembly `00-engine/` directly to AMD RDNA 4 (`gfx1201`) on Linux or bare-metal UEFI (see [`00-engine/kernels/gfx1201/README.md`](00-engine/kernels/gfx1201/README.md)):

1. **ISA Encoding Pack (`rdna4.inc`):** Translate `00-engine/kernels/gfx1100/rdna3.inc` to RDNA 4 (`gfx1201`) encodings (including `s_wait_loadcnt` / `s_wait_dscnt`) and verify byte-for-byte against `llvm-mc -mcpu=gfx1201`.
2. **Linux `amdkfd` Bring-Up:** Extend `00-engine/kernels/gfx1032/kfd.asm` to accept `gfx_target_version` `120000..120199` and emit `RSRC1_GFX12` / `RSRC2_GFX12` HSA descriptors (Wave32).
3. **Qwen4 Native Kernels:** Port Gated DeltaNet, BF16 GEMV/GEMM, 256-expert MoE router + grouped experts, 4-stream Hyper-Connections, PLE gather, and MTP head to RDNA 4.
4. **Bare-Metal UEFI (`baremetal/drivers/amd_rdna4/`):** Implement PSP, SMU, MES, MEC, SDMA, and GPUVM page-table bring-up behind [`00-engine/baremetal/hal/gpu_ops.inc`](00-engine/baremetal/hal/gpu_ops.inc) on a Linux/VFIO or dedicated bare-metal test host.

---

## 6. Git Workflow (Private Repo + Upstream Sync)

- **`origin`:** Private repo `https://github.com/ginxy/llm.asm.git`
- **`upstream`:** Upstream `https://github.com/alesha-pro/llm.asm.git`
- **Active branch:** `amd-rdna4-multi-variant`
- Pull upstream updates anytime without touching your branch:
  ```powershell
  git fetch upstream
  git checkout main
  git merge --ff-only upstream/main
  git push origin main
  git checkout amd-rdna4-multi-variant
  git rebase main
  ```
