# Variant 4: Headless Minimal Linux GPU Appliance & Docker

Turns any cheap headless Linux machine with an **AMD** (ROCm or Vulkan) or **NVIDIA** (CUDA) GPU into a zero-desktop auto-booting `llm.asm` AI appliance serving:
- **`:8080`** — OpenAI-compatible HTTP/SSE inference API
- **`:8088`** — Portable `llm.asm` Split-Pane Self-Evolving OS UI (`F1` GPU HUD, `F2` Apps, `F3` Live Canvas)

## Option A: Docker Compose (Single Command)

```bash
# AMD ROCm (Linux /dev/kfd + /dev/dri)
docker compose -f variants/appliance/docker-compose.yml --profile amd-rocm up -d

# AMD / Intel / Generic Vulkan
docker compose -f variants/appliance/docker-compose.yml --profile amd-vulkan up -d

# NVIDIA CUDA
docker compose -f variants/appliance/docker-compose.yml --profile nvidia-cuda up -d
```

## Option B: Bare Minimal Linux (`systemd`, No Docker)

```bash
sudo ./variants/appliance/setup-linux-appliance.sh --variant auto
```
