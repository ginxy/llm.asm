#!/usr/bin/env bash
# Turn a minimal headless Ubuntu/Debian/Arch PC with an AMD (priority) or NVIDIA GPU
# into a zero-desktop auto-booting llm.asm AI appliance (:8080 API + :8088 OS UI).
#
# Usage:
#   sudo ./variants/appliance/setup-linux-appliance.sh [--variant auto|amd-rocm|amd-vulkan|nvidia-cuda]
set -euo pipefail

VARIANT="auto"
API_PORT="8080"
OS_PORT="8088"
RUN_USER="${SUDO_USER:-$USER}"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --variant) VARIANT="$2"; shift 2 ;;
        --port) API_PORT="$2"; shift 2 ;;
        --os-port) OS_PORT="$2"; shift 2 ;;
        --user) RUN_USER="$2"; shift 2 ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
    esac
done

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
chmod +x "$REPO_ROOT/variants/portable/deploy.sh" "$REPO_ROOT/variants/os-shell/launch-os.sh"

sed -e "s|__REPO__|${REPO_ROOT}|g" \
    -e "s|__USER__|${RUN_USER}|g" \
    -e "s|__VARIANT__|${VARIANT}|g" \
    -e "s|__PORT__|${API_PORT}|g" \
    -e "s|__OS_PORT__|${OS_PORT}|g" \
    "$REPO_ROOT/variants/appliance/systemd/llm-asm-gpu.service" \
    > /etc/systemd/system/llm-asm-gpu.service

systemctl daemon-reload
systemctl enable --now llm-asm-gpu.service
echo "[ok] llm.asm headless GPU appliance enabled (API :${API_PORT}, OS UI :${OS_PORT})"
echo "[tip] Check logs: journalctl -u llm-asm-gpu.service -f"
