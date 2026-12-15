#!/usr/bin/env bash
# A Pi cannot hold Qwen4-35B-A3B. The board is the chat OS; the GPU machine serves the model.
set -euo pipefail
echo "Qwen4-35B-A3B does not fit on this board."
echo "On the GPU machine:"
echo "  .\\variants\\portable\\deploy.ps1 -Listen 0.0.0.0"
echo "On this Pi:"
echo "  sudo ./variants/rpi-appliance/install-rpi-thin-os.sh --backend http://<gpu-ip>:8080"
exit 2
