# Variant 3: Raspberry Pi & Small-Device OS Deployments

Three concrete ways to put the `llm.asm` OS experience onto a **Raspberry Pi, mini-PC, or any small ARM/x86 device** while keeping massive AMD/NVIDIA GPU performance:

| Mode | Architecture | Performance | Best For |
|---|---|---|---|
| **3A · Pi Thin-OS Kiosk (Recommended)** | Pi runs `llm_asm_os.py` (split-pane UI + apps + HUD) or `pi_client.py` TUI; AMD/NVIDIA box on LAN runs Qwen4 over HTTP/SSE | **Full GPU speed (100–130+ tok/s)**, ~5 ms LAN overhead | Daily driver: silent Pi on your desk, cheap AMD GPU rig in a closet |
| **3B · Distributed `ggml-rpc` Cluster** | Pi runs `llama-server` coordinator; 1+ AMD/NVIDIA boxes run `ggml-rpc-server` workers over Gigabit/2.5GbE LAN | Pools VRAM across multiple cheap AMD/NVIDIA GPUs | Combining multiple 16–24 GB AMD cards for larger models |
| **3C · Pi without a GPU host** | A Pi cannot hold Qwen4-35B-A3B. `deploy-rpi-local.sh` exits and points at the thin OS plus the GPU machine. | — | Do not run a smaller model in place of the flagship |

## Mode 3A: Pi Thin-OS Kiosk (Fastest & Simplest)

1. On your **AMD/NVIDIA GPU box**:
   ```powershell
   .\variants\portable\deploy.ps1 -Listen 0.0.0.0 -Port 8080
   ```
2. On your **Raspberry Pi**:
   - **Terminal TUI (zero install):**
     ```bash
     python3 variants/portable/pi_client.py --host <gpu-box-ip> --port 8080
     ```
   - **Full Split-Pane Web OS + systemd autostart:**
     ```bash
     sudo ./variants/rpi-appliance/install-rpi-thin-os.sh --backend http://<gpu-box-ip>:8080
     ```
   - **Optional Fullscreen Kiosk on Pi display:**
     ```bash
     ./variants/rpi-appliance/kiosk-autostart.sh http://127.0.0.1:8088
     ```

## Mode 3B: Multi-GPU `ggml-rpc` Cluster

1. On each **AMD or NVIDIA GPU worker box**:
   ```powershell
   # Windows worker
   .\variants\rpi-appliance\start-gpu-worker.ps1 -Listen 0.0.0.0 -Port 50052
   ```
   ```bash
   # Linux worker
   ./variants/rpi-appliance/start-gpu-worker.sh
   ```
2. On the **Raspberry Pi / coordinator**:
   ```bash
   ./variants/rpi-appliance/start-rpc-coordinator.sh \
     --rpc 192.168.1.50:50052,192.168.1.51:50052 \
     --model /path/to/Qwen4-35B-A3B-UD-Q5_K_XL-00001-of-00002.gguf
   ```

## Mode 3C: Standalone Offline Pi

```bash
./variants/rpi-appliance/deploy-rpi-local.sh
```
