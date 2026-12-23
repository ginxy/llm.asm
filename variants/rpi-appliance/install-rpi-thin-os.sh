#!/usr/bin/env bash
# Mode 3A: Install the portable llm.asm Split-Pane AI OS on a Raspberry Pi (or any small Linux board).
# The Pi hosts the OS shell + UI + sandboxed apps; the AMD/NVIDIA GPU box on LAN runs Qwen4 at 100+ tok/s.
#
# Usage:
#   sudo ./variants/rpi-appliance/install-rpi-thin-os.sh --backend http://192.168.1.50:8080
set -euo pipefail

BACKEND=""
OS_PORT="8088"
API_KEY=""
INSTALL_DIR="/opt/llm-asm-os"
RUN_USER="${SUDO_USER:-$USER}"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --backend) BACKEND="${2%/}"; shift 2 ;;
        --port) OS_PORT="$2"; shift 2 ;;
        --api-key) API_KEY="$2"; shift 2 ;;
        --user) RUN_USER="$2"; shift 2 ;;
        *) echo "Unknown arg: $1" >&2; exit 2 ;;
    esac
done

if [[ -z "$BACKEND" ]]; then
    echo "Usage: sudo $0 --backend http://<gpu-box-ip>:8080 [--port 8088] [--api-key <token>]" >&2
    exit 2
fi

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
mkdir -p "$INSTALL_DIR/variants/os-shell" "$INSTALL_DIR/variants/portable"
cp "$REPO_ROOT/variants/os-shell/llm_asm_os.py" "$INSTALL_DIR/variants/os-shell/"
cp "$REPO_ROOT/variants/portable/pi_client.py" "$INSTALL_DIR/variants/portable/"
cp "$REPO_ROOT/variants/portable/probe_gpu.py" "$INSTALL_DIR/variants/portable/"
RUN_GROUP="$(id -gn "$RUN_USER")"
chown -R "$RUN_USER":"$RUN_GROUP" "$INSTALL_DIR"

ENV_FILE="$INSTALL_DIR/llm-asm-os.env"
printf 'LLM_ASM_API_KEY=%s\n' "$API_KEY" > "$ENV_FILE"
chown "$RUN_USER":"$RUN_GROUP" "$ENV_FILE"
chmod 600 "$ENV_FILE"

sed -e "s|__BACKEND__|${BACKEND}|g" \
    -e "s|__PORT__|${OS_PORT}|g" \
    -e "s|__USER__|${RUN_USER}|g" \
    -e "s|__INSTALL_DIR__|${INSTALL_DIR}|g" \
    "$REPO_ROOT/variants/rpi-appliance/systemd/llm-asm-os.service" \
    > /etc/systemd/system/llm-asm-os.service

systemctl daemon-reload
systemctl enable --now llm-asm-os.service
echo "[ok] llm.asm Thin-OS active on http://$(hostname -I | awk '{print $1}'):${OS_PORT} -> ${BACKEND}"
HOSTPORT="${BACKEND#http://}"
HOSTPORT="${HOSTPORT#https://}"
HOSTPORT="${HOSTPORT%%/*}"
GPU_HOST="${HOSTPORT%%:*}"
GPU_PORT="${HOSTPORT##*:}"
if [[ "$GPU_PORT" == "$HOSTPORT" ]]; then GPU_PORT="8080"; fi
echo "[tip] For terminal-only Pi: python3 ${INSTALL_DIR}/variants/portable/pi_client.py --host ${GPU_HOST} --port ${GPU_PORT}"
