#!/usr/bin/env bash
# Mode 3B: Run llama-server coordinator on a Raspberry Pi / mini-PC while
# offloading GPU layers across one or more LAN AMD/NVIDIA ggml-rpc-server boxes.
#
# Example:
#   ./variants/rpi-appliance/start-rpc-coordinator.sh \
#     --rpc 192.168.1.50:50052,192.168.1.51:50052 \
#     --model /path/to/Qwen4-35B-A3B-UD-Q5_K_XL-00001-of-00002.gguf
set -euo pipefail

RPC_HOSTS=""
MODEL=""
PORT="8080"
CONTEXT="8192"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --rpc) RPC_HOSTS="$2"; shift 2 ;;
        --model) MODEL="$2"; shift 2 ;;
        --port) PORT="$2"; shift 2 ;;
        --context) CONTEXT="$2"; shift 2 ;;
        *) echo "Unknown arg: $1" >&2; exit 2 ;;
    esac
done

if [[ -z "$RPC_HOSTS" || -z "$MODEL" ]]; then
    echo "Usage: $0 --rpc host1:50052[,host2:50052] --model /path/to/model.gguf [--port 8080]" >&2
    exit 2
fi

model_lc="${MODEL,,}"
case "$model_lc" in
    *qwen4*) ;;
    *qwen3*|*qwen2*|*qwen1*|*llama-*|*gemma*|*phi-*|*mistral*|*mixtral*|*0.6b*|*0.8b*)
        echo "Refusing $MODEL: the coordinator serves Qwen4 or a larger flagship, not a smaller model." >&2
        exit 2
        ;;
esac

IFS=',' read -ra RPC_LIST <<< "$RPC_HOSTS"
DEVICE=""
for i in "${!RPC_LIST[@]}"; do
    if [[ -n "$DEVICE" ]]; then DEVICE+=","; fi
    DEVICE+="RPC${i}"
done
echo "[rpc-coordinator] device $DEVICE"

LLAMA_SERVER="${LLAMA_SERVER:-$(command -v llama-server || true)}"
if [[ -z "$LLAMA_SERVER" ]]; then
    echo "llama-server not found in PATH. Build llama.cpp with -DGGML_RPC=ON on the Pi." >&2
    exit 2
fi

exec "$LLAMA_SERVER" \
    --model "$MODEL" \
    --rpc "$RPC_HOSTS" \
    --host 0.0.0.0 \
    --port "$PORT" \
    -ngl 999 \
    -c "$CONTEXT" \
    -fa on \
    --jinja \
    --load-mode mmap \
    --lazy-mode on \
    --spec-type draft-mtp \
    --spec-draft-n-max 2 \
    --device "$DEVICE" \
    -np 1 \
    -ot "per_layer_token_embd=CPU"
