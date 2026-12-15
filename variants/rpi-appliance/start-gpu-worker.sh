#!/usr/bin/env bash
# Start a ggml-rpc-server GPU worker on a Linux AMD/NVIDIA host.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LISTEN="${LISTEN:-0.0.0.0}"
PORT="${PORT:-50052}"
VARIANT="${VARIANT:-amd-vulkan}"

case "$VARIANT" in
    amd-rocm)   BIN="$ROOT/variants/runtime/llama-linux-rocm/ggml-rpc-server" ;;
    amd-vulkan) BIN="$ROOT/variants/runtime/llama-linux-vulkan/ggml-rpc-server" ;;
    nvidia-cuda) BIN="$ROOT/variants/runtime/llama-linux-cuda/ggml-rpc-server" ;;
    *) echo "Unknown VARIANT=$VARIANT" >&2; exit 2 ;;
esac

if [[ ! -x "$BIN" ]]; then
    echo "ggml-rpc-server for $VARIANT is not at $BIN. Run ./variants/portable/deploy.sh --variant $VARIANT first." >&2
    exit 2
fi
if command -v pgrep >/dev/null 2>&1 && pgrep -x llama-server >/dev/null 2>&1; then
    echo "[stop] llama-server is already using the GPU. Stop it before starting an RPC worker; a second GPU process collapses decode." >&2
    exit 0
fi

case "$VARIANT" in
    amd-rocm) DEVICE="ROCm0" ;;
    nvidia-cuda) DEVICE="CUDA0" ;;
    *) DEVICE="Vulkan0" ;;
esac
unset GGML_BACKEND_PATH || true
echo "[rpc-worker] $BIN -d $DEVICE -H $LISTEN -p $PORT"
cd "$(dirname "$BIN")"
exec ./ggml-rpc-server -H "$LISTEN" -p "$PORT" -d "$DEVICE"
