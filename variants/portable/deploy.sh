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
PRESET=""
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
REPLACE="0"
OS_PORT="8088"
RELEASE_TAG="b13302"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --variant) VARIANT="$2"; shift 2 ;;
        --model) MODEL="$2"; shift 2 ;;
        --preset) PRESET="$2"; shift 2 ;;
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
        --replace) REPLACE="1"; shift ;;
        --os-port) OS_PORT="$2"; shift 2 ;;
        -h|--help)
            echo "Usage: $0 [--variant auto|amd-rocm|amd-vulkan|nvidia-cuda|vulkan|cpu] [--model PATH] [--preset NAME] [--replace] [--listen IP] [--port PORT] [--context N] [--kv-quant f16|q8_0|q4_0] [--mtp-depth N] [--lazy-mode auto|on|off] [--n-cpu-moe N] [--api-key KEY] [--bench] [--with-os-ui]"
            exit 0
            ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
    esac
done

if [[ -n "$PRESET" && -z "$MODEL" ]]; then
    set +e
    MODEL="$(python3 "$ROOT/variants/portable/fetch_model.py" --locate-preset "$PRESET")"
    LOCATE_RC=$?
    set -e
    if [[ "$LOCATE_RC" -eq 3 ]]; then
        if pgrep -f "fetch_model.py --preset ${PRESET}( |$)" >/dev/null 2>&1; then
            echo "[fetch] preset $PRESET is already downloading. The running server was left in place." >&2
            exit 3
        fi
        echo "[fetch] preset $PRESET"
        python3 -m pip install -q -U huggingface_hub hf_xet
        python3 "$ROOT/variants/portable/fetch_model.py" --preset "$PRESET"
        MODEL="$(python3 "$ROOT/variants/portable/fetch_model.py" --locate-preset "$PRESET")"
    elif [[ "$LOCATE_RC" -ne 0 ]]; then
        exit "$LOCATE_RC"
    fi
fi

if command -v pgrep >/dev/null 2>&1 && pgrep -x llama-server >/dev/null 2>&1; then
    if [[ "$REPLACE" == "1" && -n "$MODEL" ]]; then
        echo "[replace] stopping llama-server so $MODEL can load" >&2
        pkill -x llama-server || true
        for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30; do
            pgrep -x llama-server >/dev/null 2>&1 || break
            sleep 1
        done
        if pgrep -x llama-server >/dev/null 2>&1; then
            echo "llama-server did not exit" >&2
            exit 1
        fi
    else
        echo "[stop] llama-server is already using the GPU. Stop it before another deploy or bench; a second copy collapses decode." >&2
        exit 0
    fi
fi

PROBE_JSON="$(python3 "$ROOT/variants/portable/probe_gpu.py" --json 2>/dev/null || echo '{"primary_vendor":"cpu","primary_name":"CPU","primary_vram_mib":0,"recommended_variant":"vulkan"}')"
PRIMARY_VENDOR="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("primary_vendor","cpu"))' "$PROBE_JSON")"
PRIMARY_NAME="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("primary_name","CPU"))' "$PROBE_JSON")"
VRAM_MIB="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("primary_vram_mib",0))' "$PROBE_JSON")"
RAM_MIB="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("ram_total_mib",0))' "$PROBE_JSON")"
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
MODEL="$(python3 "$ROOT/variants/portable/resolve_model.py" --root "$ROOT" --vram-mib "${VRAM_MIB:-0}" --ram-mib "${RAM_MIB:-0}" --model "$MODEL")"
RESOLVE_RC=$?
set -e
if [[ "$RESOLVE_RC" -eq 3 ]]; then
    PRESET="qwen4-32gb"
    if [[ "${VRAM_MIB:-0}" -gt 0 && "${VRAM_MIB}" -lt 18000 ]]; then PRESET="qwen4-16gb"
    elif [[ "${VRAM_MIB:-0}" -gt 0 && "${VRAM_MIB}" -lt 28000 ]]; then PRESET="qwen4-24gb"; fi
    echo "[fetch] no weights yet; downloading preset $PRESET"
    python3 -m pip install -q -U huggingface_hub hf_xet
    python3 "$ROOT/variants/portable/fetch_model.py" --preset "$PRESET"
    MODEL="$(python3 "$ROOT/variants/portable/resolve_model.py" --root "$ROOT" --vram-mib "${VRAM_MIB:-0}" --ram-mib "${RAM_MIB:-0}")" || true
elif [[ "$RESOLVE_RC" -ne 0 ]]; then
    exit "$RESOLVE_RC"
fi
if [[ -z "$MODEL" || ! -f "$MODEL" ]]; then
    echo "Qwen4 weights did not land under $ROOT/models" >&2
    exit 2
fi

INSPECT_JSON="$(python3 "$ROOT/variants/portable/resolve_model.py" --root "$ROOT" --vram-mib "${VRAM_MIB:-0}" --ram-mib "${RAM_MIB:-0}" --model "$MODEL" --inspect)"
MODEL_ARCH="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("arch","unknown"))' "$INSPECT_JSON")"
HAS_PLE="$(python3 -c 'import json,sys; print("1" if json.loads(sys.argv[1]).get("has_ple") else "0")' "$INSPECT_JSON")"
HAS_MTP="$(python3 -c 'import json,sys; print("1" if json.loads(sys.argv[1]).get("has_mtp") else "0")' "$INSPECT_JSON")"
FITS_VRAM="$(python3 -c 'import json,sys; print("1" if json.loads(sys.argv[1]).get("fits_vram_only") else "0")' "$INSPECT_JSON")"
TOTAL_GIB="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("total_gib",0))' "$INSPECT_JSON")"

BLOCK_COUNT="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("block_count",48))' "$INSPECT_JSON")"
EST_GPU_GIB="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("est_gpu_gib",0))' "$INSPECT_JSON")"
IS_MOE="$(python3 -c 'import json,sys; print("1" if json.loads(sys.argv[1]).get("is_moe") else "0")' "$INSPECT_JSON")"

USE_AUTO_FIT="0"
if [[ "$VARIANT" != "cpu" && "$FITS_VRAM" == "0" && "$N_CPU_MOE" -lt 0 ]]; then
    if [[ "$HAS_PLE" == "1" && "$IS_MOE" == "1" ]]; then
        N_CPU_MOE="$(python3 -c "import math; v=max(4.0,(${VRAM_MIB:-32768}/1024.0)-5.0); r=min(0.95,max(0.1,v/max(${EST_GPU_GIB:-48},1.0))); print(math.ceil(${BLOCK_COUNT:-48}*(1.0-r)))")"
        echo "[vram-plan] has_ple=1 + est_gpu=${EST_GPU_GIB}GiB > VRAM -> auto --n-cpu-moe $N_CPU_MOE / ${BLOCK_COUNT}"
        NGL="999"
    else
        USE_AUTO_FIT="1"
        NGL="auto"
    fi
elif [[ "$VARIANT" == "cpu" ]]; then
    NGL="0"
else
    NGL="999"
fi
[[ "$N_CPU_MOE" -lt 0 ]] && N_CPU_MOE="0"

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
echo "[inspect]  arch=$MODEL_ARCH size=${TOTAL_GIB}GiB ple=$HAS_PLE mtp=$HAS_MTP fits_vram=$FITS_VRAM auto_fit=$USE_AUTO_FIT"

if [[ "$BENCH" == "1" ]]; then
    BENCH_ARGS=(-m "$MODEL" -fa on -p 512 -n 128 -r 2 -lm mmap -lzm "$LAZY_MODE" -ctk "$KV_QUANT" -ctv "$KV_QUANT" --device "$DEVICE")
    if [[ "$USE_AUTO_FIT" == "1" ]]; then
        BENCH_ARGS+=(-fitt 1024)
    else
        BENCH_ARGS+=(-ngl "$NGL")
    fi
    [[ "$HAS_PLE" == "1" ]] && BENCH_ARGS+=(-ot "per_layer_token_embd=CPU")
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
[[ "$USE_AUTO_FIT" == "1" ]] && SERVER_ARGS+=(-fit on -fitt 1024)
[[ "$HAS_PLE" == "1" ]] && SERVER_ARGS+=(-ot "per_layer_token_embd=CPU")
if [[ "$HAS_MTP" == "1" && "$MTP_DEPTH" -gt 0 ]]; then
    SERVER_ARGS+=(--spec-type draft-mtp --spec-draft-n-max "$MTP_DEPTH")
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
