#!/usr/bin/env bash
# Portable Linux/macOS launcher for llm.asm variants (AMD ROCm/Vulkan priority + NVIDIA CUDA).
#
# Examples:
#   ./variants/portable/deploy.sh
#   ./variants/portable/deploy.sh --variant amd-rocm --listen 0.0.0.0
#   ./variants/portable/deploy.sh --variant amd-vulkan --bench
#   ./variants/portable/deploy.sh --with-os-ui
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
RUNTIME="$ROOT/variants/runtime"
mkdir -p "$RUNTIME"

VARIANT="auto"
MODEL=""
LISTEN="127.0.0.1"
PORT="8080"
CONTEXT="8192"
KV_QUANT="f16"
MTP_DEPTH="2"
LAZY_MODE="on"
N_CPU_MOE="-1"
API_KEY=""
BENCH="0"
WITH_OS_UI="0"
OS_PORT="8088"
RELEASE_TAG="b13302"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --variant) VARIANT="$2"; shift 2 ;;
        --model) MODEL="$2"; shift 2 ;;
        --listen) LISTEN="$2"; shift 2 ;;
        --port) PORT="$2"; shift 2 ;;
        --context) CONTEXT="$2"; shift 2 ;;
        --kv-quant) KV_QUANT="$2"; shift 2 ;;
        --mtp-depth) MTP_DEPTH="$2"; shift 2 ;;
        --lazy-mode) LAZY_MODE="$2"; shift 2 ;;
        --n-cpu-moe) N_CPU_MOE="$2"; shift 2 ;;
        --api-key) API_KEY="$2"; shift 2 ;;
        --bench) BENCH="1"; shift ;;
        --with-os-ui) WITH_OS_UI="1"; shift ;;
        --os-port) OS_PORT="$2"; shift 2 ;;
        -h|--help)
            echo "Usage: $0 [--variant auto|amd-rocm|amd-vulkan|nvidia-cuda|vulkan|cpu] [--model PATH] [--listen IP] [--port PORT] [--context N] [--kv-quant f16|q8_0|q4_0] [--mtp-depth N] [--lazy-mode auto|on|off] [--n-cpu-moe N] [--api-key KEY] [--bench] [--with-os-ui]"
            exit 0
            ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
    esac
done

PROBE_JSON="$(python3 "$ROOT/variants/portable/probe_gpu.py" --json 2>/dev/null || echo '{"primary_vendor":"cpu","primary_name":"CPU","primary_vram_mib":0,"recommended_variant":"vulkan"}')"
PRIMARY_VENDOR="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("primary_vendor","cpu"))' "$PROBE_JSON")"
PRIMARY_NAME="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("primary_name","CPU"))' "$PROBE_JSON")"
VRAM_MIB="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("primary_vram_mib",0))' "$PROBE_JSON")"
RECOMMENDED="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("recommended_variant","vulkan"))' "$PROBE_JSON")"

echo "[hardware] ${PRIMARY_VENDOR^^}: $PRIMARY_NAME | VRAM: ${VRAM_MIB} MiB"

ARCH="$(uname -m)"
if [[ "$ARCH" == "aarch64" || "$ARCH" == "arm64" || "$ARCH" == "armv7l" ]]; then
    if [[ "${VRAM_MIB:-0}" -lt 16000 ]]; then
        if [[ -z "${LLM_ASM_HOST:-}" ]]; then
            echo "[small-device] ${ARCH} cannot hold Qwen4. Set LLM_ASM_HOST to the GPU machine." >&2
            echo "Example: LLM_ASM_HOST=192.168.1.50 $0" >&2
            exit 2
        fi
        echo "[small-device] ${ARCH} cannot hold Qwen4. OS UI -> http://0.0.0.0:${OS_PORT}  backend -> http://${LLM_ASM_HOST}:${PORT}"
        exec python3 "$ROOT/variants/os-shell/llm_asm_os.py" \
            --backend "http://${LLM_ASM_HOST}:${PORT}" --host 0.0.0.0 --port "${OS_PORT}" --backend-label "remote"
    fi
fi

if command -v pgrep >/dev/null 2>&1 && pgrep -x llama-server >/dev/null 2>&1; then
    echo "[stop] llama-server is already using the GPU. Stop it before another deploy or bench; a second copy collapses decode." >&2
    exit 0
fi

if [[ "$VARIANT" == "auto" ]]; then
    VARIANT="$RECOMMENDED"
fi

fetch_tar() {
    local name="$1" url="$2" dest="$RUNTIME/$3"
    local archive="$RUNTIME/$name"
    if [[ ! -s "$archive" ]]; then
        echo "[download] $name" >&2
        curl -fL --retry 3 -o "$archive" "$url"
    fi
    if [[ ! -x "$dest/llama-server" && ! -x "$dest/build/bin/llama-server" ]]; then
        rm -rf "$dest"
        mkdir -p "$dest"
        echo "[extract]  $name -> $dest" >&2
        tar -xf "$archive" -C "$dest"
    fi
    if [[ -x "$dest/llama-server" ]]; then
        echo "$dest"
    elif [[ -x "$dest/build/bin/llama-server" ]]; then
        echo "$dest/build/bin"
    else
        find "$dest" -maxdepth 3 -name llama-server -type f -printf '%h\n' | head -n 1
    fi
}

vulkan_dir() {
    if [[ "$ARCH" == "aarch64" || "$ARCH" == "arm64" ]]; then
        fetch_tar "llama-ubuntu-vulkan-arm64.tar.gz" "https://github.com/ggml-org/llama.cpp/releases/download/${RELEASE_TAG}/llama-${RELEASE_TAG}-bin-ubuntu-vulkan-arm64.tar.gz" "llama-linux-vulkan"
    else
        fetch_tar "llama-ubuntu-vulkan.tar.gz" "https://github.com/ggml-org/llama.cpp/releases/download/${RELEASE_TAG}/llama-${RELEASE_TAG}-bin-ubuntu-vulkan-x64.tar.gz" "llama-linux-vulkan"
    fi
}

BIN_DIR=""
if command -v llama-server >/dev/null 2>&1 && [[ -n "${LLAMA_CPP_USE_SYSTEM:-}" ]]; then
    BIN_DIR="$(dirname "$(command -v llama-server)")"
else
    case "$VARIANT" in
        amd-rocm)
            if [[ "$ARCH" == "aarch64" || "$ARCH" == "arm64" ]]; then
                echo "[warn] no ARM64 ROCm package; using Vulkan." >&2
                VARIANT="amd-vulkan"
                BIN_DIR="$(vulkan_dir)"
            else
                BIN_DIR="$(fetch_tar "llama-ubuntu-rocm.tar.gz" "https://github.com/ggml-org/llama.cpp/releases/download/${RELEASE_TAG}/llama-${RELEASE_TAG}-bin-ubuntu-rocm-10.0-x64.tar.gz" "llama-linux-rocm")"
                unset GGML_BACKEND_PATH || true
                if ! ( cd "$BIN_DIR" && ./llama-bench --list-devices ) 2>&1 | grep -qE 'ROCm[0-9]+:'; then
                    echo "[warn] ROCm backend did not detect a GPU; falling back to amd-vulkan." >&2
                    VARIANT="amd-vulkan"
                    BIN_DIR="$(vulkan_dir)"
                fi
            fi
            ;;
        amd-vulkan|vulkan|cpu)
            BIN_DIR="$(vulkan_dir)"
            ;;
        nvidia-cuda)
            if [[ "$ARCH" == "aarch64" || "$ARCH" == "arm64" ]]; then SUFFIX="arm64"; else SUFFIX="x64"; fi
            BIN_DIR="$(fetch_tar "llama-ubuntu-cuda-${SUFFIX}.tar.gz" "https://github.com/ggml-org/llama.cpp/releases/download/${RELEASE_TAG}/llama-${RELEASE_TAG}-bin-ubuntu-cuda-13.5-${SUFFIX}.tar.gz" "llama-linux-cuda")"
            if ! find "$BIN_DIR" -maxdepth 1 -name 'libcudart.so*' | grep -q .; then
                cudart="$RUNTIME/cudart-ubuntu-cuda-${SUFFIX}.tar.gz"
                if [[ ! -s "$cudart" ]]; then
                    echo "[download] cudart-ubuntu-cuda-${SUFFIX}.tar.gz" >&2
                    curl -fL --retry 3 -o "$cudart" "https://github.com/ggml-org/llama.cpp/releases/download/${RELEASE_TAG}/cudart-llama-${RELEASE_TAG}-bin-ubuntu-cuda-13.5-${SUFFIX}.tar.gz"
                fi
                echo "[extract] cudart -> $BIN_DIR" >&2
                tar -xf "$cudart" -C "$BIN_DIR"
            fi
            unset GGML_BACKEND_PATH || true
            if ! ( cd "$BIN_DIR" && ./llama-bench --list-devices ) 2>&1 | grep -qE 'CUDA[0-9]+:'; then
                echo "[warn] CUDA backend did not detect an NVIDIA GPU. Falling back to vulkan." >&2
                VARIANT="vulkan"
                BIN_DIR="$(vulkan_dir)"
            fi
            ;;
        *)
            echo "Unsupported variant: $VARIANT" >&2; exit 2 ;;
    esac
fi

set +e
MODEL="$(python3 "$ROOT/variants/portable/resolve_model.py" --root "$ROOT" --vram-mib "${VRAM_MIB:-0}" --model "$MODEL")"
RESOLVE_RC=$?
set -e
if [[ "$RESOLVE_RC" -eq 3 ]]; then
    PRESET="qwen4-32gb"
    if [[ "${VRAM_MIB:-0}" -gt 0 && "${VRAM_MIB}" -lt 18000 ]]; then PRESET="qwen4-16gb"
    elif [[ "${VRAM_MIB:-0}" -gt 0 && "${VRAM_MIB}" -lt 28000 ]]; then PRESET="qwen4-24gb"; fi
    echo "[fetch] no weights yet; downloading preset $PRESET"
    python3 -m pip install -q -U huggingface_hub hf_xet
    python3 "$ROOT/variants/portable/fetch_model.py" --preset "$PRESET"
    MODEL="$(python3 "$ROOT/variants/portable/resolve_model.py" --root "$ROOT" --vram-mib "${VRAM_MIB:-0}")" || true
elif [[ "$RESOLVE_RC" -ne 0 ]]; then
    exit "$RESOLVE_RC"
fi
if [[ -z "$MODEL" || ! -f "$MODEL" ]]; then
    echo "Qwen4 weights did not land under $ROOT/models" >&2
    exit 2
fi

IS_QWEN4="0"
[[ "$MODEL" == *Qwen4* || "$MODEL" == *qwen4* ]] && IS_QWEN4="1"
NGL="999"
[[ "$VARIANT" == "cpu" ]] && NGL="0"

if [[ "$N_CPU_MOE" -lt 0 ]]; then
    if [[ "$IS_QWEN4" == "1" && "$VARIANT" != "cpu" && "$VRAM_MIB" -gt 0 && "$VRAM_MIB" -lt 22000 ]]; then
        if [[ "$VRAM_MIB" -ge 15000 ]]; then N_CPU_MOE="16"
        elif [[ "$VRAM_MIB" -ge 11000 ]]; then N_CPU_MOE="24"
        else N_CPU_MOE="32"; fi
        echo "[vram-plan] VRAM=${VRAM_MIB} MiB < 22 GiB -> enabling --n-cpu-moe $N_CPU_MOE"
    else
        N_CPU_MOE="0"
    fi
fi

case "$VARIANT" in
    amd-rocm) DEVICE="ROCm0" ;;
    nvidia-cuda) DEVICE="CUDA0" ;;
    cpu) DEVICE="none" ;;
    *) DEVICE="Vulkan0" ;;
esac
if [[ -z "$API_KEY" && "$LISTEN" != "127.0.0.1" && "$LISTEN" != "localhost" && "$LISTEN" != "::1" ]]; then
    API_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(16))')"
    echo "[auth] LAN bind $LISTEN has no key. Generated one. Give it to the Pi client: --api-key $API_KEY" >&2
fi
echo "[variant]  $VARIANT ($BIN_DIR) device $DEVICE"
echo "[model]    $MODEL"

if [[ "$BENCH" == "1" ]]; then
    BENCH_ARGS=(-m "$MODEL" -ngl "$NGL" -fa on -p 512 -n 128 -r 3 -lm mmap -lzm "$LAZY_MODE" -ctk "$KV_QUANT" -ctv "$KV_QUANT" --device "$DEVICE")
    [[ "$IS_QWEN4" == "1" ]] && BENCH_ARGS+=(-ot "per_layer_token_embd=CPU")
    [[ "$N_CPU_MOE" -gt 0 ]] && BENCH_ARGS+=(-ncmoe "$N_CPU_MOE")
    unset GGML_BACKEND_PATH || true
    cd "$BIN_DIR"
    exec ./llama-bench "${BENCH_ARGS[@]}"
fi

SERVER_ARGS=(
    --model "$MODEL"
    --host "$LISTEN"
    --port "$PORT"
    -ngl "$NGL"
    --parallel 1
    -c "$CONTEXT"
    -fa on
    -ctk "$KV_QUANT"
    -ctv "$KV_QUANT"
    --jinja
    --load-mode mmap
    --lazy-mode "$LAZY_MODE"
    --temp 1.0
    --top-p 0.95
    --top-k 20
    --min-p 0.0
    --device "$DEVICE"
)
if [[ "$IS_QWEN4" == "1" ]]; then
    SERVER_ARGS+=(-ot "per_layer_token_embd=CPU")
    if [[ "$MTP_DEPTH" -gt 0 ]]; then
        SERVER_ARGS+=(--spec-type draft-mtp --spec-draft-n-max "$MTP_DEPTH")
    fi
fi
[[ "$N_CPU_MOE" -gt 0 ]] && SERVER_ARGS+=(--n-cpu-moe "$N_CPU_MOE")
[[ -n "$API_KEY" ]] && SERVER_ARGS+=(--api-key "$API_KEY")

OS_PID=""
cleanup() {
    if [[ -n "$OS_PID" ]]; then
        kill "$OS_PID" 2>/dev/null || true
    fi
}
trap cleanup EXIT

if [[ "$WITH_OS_UI" == "1" ]]; then
    BACKEND_HOST="$LISTEN"
    [[ "$BACKEND_HOST" == "0.0.0.0" ]] && BACKEND_HOST="127.0.0.1"
    OS_ARGS=("$ROOT/variants/os-shell/llm_asm_os.py" --backend "http://${BACKEND_HOST}:${PORT}" --host "$LISTEN" --port "$OS_PORT" --backend-label "$VARIANT")
    [[ -n "$API_KEY" ]] && OS_ARGS+=(--api-key "$API_KEY")
    echo "[os-shell] starting llm.asm split-pane OS UI on http://${BACKEND_HOST}:${OS_PORT}"
    python3 "${OS_ARGS[@]}" &
    OS_PID="$!"
fi

echo "[serve]    API: http://${LISTEN}:${PORT}"
unset GGML_BACKEND_PATH || true
cd "$BIN_DIR"
exec ./llama-server "${SERVER_ARGS[@]}"
