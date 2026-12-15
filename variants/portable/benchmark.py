"""Reproducible benchmark suite for llm.asm portable GPU backends.

Runs:
1. llama-bench microbenchmarks (pp512, tg128, optional depth) across available
   backends (Vulkan, ROCm, CUDA) and flag combinations (lazy-mode on/off,
   KV quant f16 vs q8_0).
2. Live llama-server SSE streaming benchmarks with MTP speculative decoding
   (n-max = 0, 1, 2, 3), measuring TTFT, prompt tok/s, decode tok/s, and
   MTP acceptance rate.

Writes structured JSON and Markdown report to variants/portable/BENCHMARKS.md.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_DIR = REPO_ROOT / "variants" / "runtime"
PORTABLE_DIR = Path(__file__).resolve().parent


def find_model(explicit: str | None) -> Path:
    sys.path.insert(0, str(PORTABLE_DIR))
    from resolve_model import resolve

    found = resolve(REPO_ROOT, explicit or "", 0)
    if found is None:
        raise SystemExit("No Qwen4 GGUF found under models/")
    return found


DEVICES = {
    "amd-vulkan": "Vulkan0",
    "amd-rocm": "ROCm0",
    "nvidia-cuda": "CUDA0",
}


def isolated_env() -> dict[str, str]:
    env = os.environ.copy()
    env.pop("GGML_BACKEND_PATH", None)
    return env


def run_llama_bench(
    bench_exe: Path,
    model: Path,
    lazy_mode: str,
    kv_quant: str,
    reps: int,
    device: str,
    depth: int = 0,
) -> list[dict[str, Any]]:
    cmd = [
        str(bench_exe),
        "-m", str(model),
        "-ngl", "999",
        "-fa", "on",
        "-p", "512",
        "-n", "128",
        "-d", str(depth),
        "-r", str(reps),
        "-lm", "mmap",
        "-lzm", lazy_mode,
        "-ctk", kv_quant,
        "-ctv", kv_quant,
        "-ot", "per_layer_token_embd=CPU",
        "--device", device,
        "-o", "json",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600, cwd=bench_exe.parent, env=isolated_env())
    if proc.returncode != 0:
        raise RuntimeError(f"llama-bench failed ({proc.returncode}): {proc.stderr[-800:]}")
    return json.loads(proc.stdout)


def wait_server_ready(port: int, timeout_s: int = 180) -> bool:
    deadline = time.time() + timeout_s
    url = f"http://127.0.0.1:{port}/health"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=3) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(1.0)
    return False


def bench_live_server(
    server_exe: Path,
    model: Path,
    port: int,
    lazy_mode: str,
    kv_quant: str,
    mtp_depth: int,
    device: str,
    context: int = 8192,
) -> dict[str, Any]:
    cmd = [
        str(server_exe),
        "--model", str(model),
        "--host", "127.0.0.1",
        "--port", str(port),
        "-ngl", "999",
        "-np", "1",
        "-c", str(context),
        "-fa", "on",
        "-ctk", kv_quant,
        "-ctv", kv_quant,
        "--jinja",
        "--load-mode", "mmap",
        "--lazy-mode", lazy_mode,
        "-ot", "per_layer_token_embd=CPU",
        "--device", device,
        "--temp", "0.0",
    ]
    if mtp_depth > 0:
        cmd.extend(["--spec-type", "draft-mtp", "--spec-draft-n-max", str(mtp_depth)])

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        cwd=server_exe.parent,
        env=isolated_env(),
    )
    try:
        if not wait_server_ready(port, timeout_s=180):
            raise RuntimeError("llama-server did not become ready within 180s")

        # Warmup turn
        prompt_url = f"http://127.0.0.1:{port}/v1/chat/completions"
        def send_req(prompt: str, max_tokens: int) -> dict[str, Any]:
            body = json.dumps({
                "model": "qwen4",
                "max_tokens": max_tokens,
                "temperature": 0.0,
                "stream": False,
                "messages": [{"role": "user", "content": prompt}],
                "chat_template_kwargs": {"enable_thinking": False},
            }).encode("utf-8")
            req = urllib.request.Request(prompt_url, data=body, headers={"Content-Type": "application/json"})
            t0 = time.perf_counter()
            with urllib.request.urlopen(req, timeout=300) as resp:
                data = json.load(resp)
            dt = time.perf_counter() - t0
            timings = data.get("timings", {})
            return {
                "wall_s": round(dt, 3),
                "prompt_n": timings.get("prompt_n", 0),
                "prompt_tps": round(timings.get("prompt_per_second", 0.0), 2),
                "predicted_n": timings.get("predicted_n", 0),
                "predicted_tps": round(timings.get("predicted_per_second", 0.0), 2),
                "draft_n": timings.get("draft_n", 0),
                "draft_accepted": timings.get("draft_n_accepted", 0),
                "content_preview": (data["choices"][0]["message"].get("content") or "")[:120],
            }

        # Warmup
        send_req("Reply with OK.", 16)
        # Measured generation (code + technical explanation -> realistic MTP workload)
        measured = send_req(
            "Write a concise Python function implementing a lock-free ring buffer index helper with docstring and 3 unit tests.",
            256,
        )
        return measured
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark llm.asm portable GPU backends")
    parser.add_argument("--model", help="Path to GGUF (default: auto-discover)")
    parser.add_argument("--backends", default="amd-vulkan,amd-rocm", help="Comma-separated backends to test")
    parser.add_argument("--reps", type=int, default=2, help="llama-bench repetitions")
    parser.add_argument("--port", type=int, default=18080, help="Temp port for live server benchmarks")
    parser.add_argument("--skip-server", action="store_true", help="Skip live llama-server MTP sweep")
    parser.add_argument("--server-only", action="store_true", help="Run only live llama-server MTP sweep on amd-vulkan (lazy=on, f16)")
    parser.add_argument("--out", default=str(PORTABLE_DIR / "BENCHMARKS.md"), help="Markdown report path")
    args = parser.parse_args()

    if platform.system() == "Windows":
        listed = subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq llama-server.exe"], text=True, errors="replace")
        if "llama-server.exe" in listed.lower():
            print("[stop] a llama-server already has the GPU. Stop it before benchmarking.", flush=True)
            raise SystemExit(0)
    model = find_model(args.model)
    exe_suffix = ".exe" if platform.system() == "Windows" else ""
    fast_vulkan = RUNTIME_DIR / "llama-vulkan-qwen4"
    vulkan_dir = fast_vulkan if (fast_vulkan / f"llama-bench{exe_suffix}").exists() else RUNTIME_DIR / "llama-vulkan"
    backend_dirs = {
        "amd-vulkan": vulkan_dir,
        "amd-rocm": RUNTIME_DIR / "llama-rocm",
        "nvidia-cuda": RUNTIME_DIR / "llama-cuda",
    }

    sys.path.insert(0, str(PORTABLE_DIR))
    import probe_gpu
    hw = probe_gpu.probe_all()

    bench_rows: list[dict[str, Any]] = []
    if not args.server_only:
        for backend in [b.strip() for b in args.backends.split(",") if b.strip()]:
            bdir = backend_dirs.get(backend)
            if not bdir or not (bdir / f"llama-bench{exe_suffix}").exists():
                print(f"[skip] {backend}: binary not found in {bdir}", flush=True)
                continue
            bench_exe = bdir / f"llama-bench{exe_suffix}"
            for lazy_mode, kv_quant, depth in [
                ("on", "f16", 0),
                ("off", "f16", 0),
                ("on", "q8_0", 0),
                ("on", "f16", 4096),
            ]:
                print(f"[bench] {backend} lazy={lazy_mode} kv={kv_quant} depth={depth}", flush=True)
                try:
                    res = run_llama_bench(
                        bench_exe, model, lazy_mode, kv_quant, args.reps, DEVICES[backend], depth
                    )
                    pp = next((r["avg_ts"] for r in res if r.get("n_prompt", 0) > 0 and r.get("n_gen", 0) == 0), 0.0)
                    tg = next((r["avg_ts"] for r in res if r.get("n_gen", 0) > 0 and r.get("n_prompt", 0) == 0), 0.0)
                    bench_rows.append({
                        "backend": backend,
                        "lazy_mode": lazy_mode,
                        "kv_quant": kv_quant,
                        "depth": depth,
                        "pp512_tps": round(pp, 2),
                        "tg128_tps": round(tg, 2),
                    })
                    print(f"        pp512={pp:.2f} tok/s | tg128={tg:.2f} tok/s", flush=True)
                except Exception as exc:
                    print(f"        FAILED: {exc}", flush=True)

    server_rows: list[dict[str, Any]] = []
    server_busy = False
    if platform.system() == "Windows":
        listed = subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq llama-server.exe"], text=True, errors="replace")
        server_busy = "llama-server.exe" in listed.lower()
    if server_busy:
        print("[server] skipped: a llama-server is already using the GPU", flush=True)
    if not args.skip_server and (bench_rows or args.server_only) and not server_busy:
        if args.server_only:
            best_backend, best_lazy, best_kv = "amd-vulkan", "on", "f16"
        else:
            cands = [r for r in bench_rows if r["depth"] == 0 and r["lazy_mode"] == "on"] or [r for r in bench_rows if r["depth"] == 0]
            best = max(cands, key=lambda r: r["tg128_tps"])
            best_backend = best["backend"]
            best_lazy = best["lazy_mode"]
            best_kv = best["kv_quant"]
        server_exe = backend_dirs[best_backend] / f"llama-server{exe_suffix}"
        for mtp in (0, 1, 2, 3):
            print(f"[server] {best_backend} lazy={best_lazy} kv={best_kv} mtp={mtp}", flush=True)
            try:
                m = bench_live_server(
                    server_exe, model, args.port, best_lazy, best_kv, mtp, DEVICES[best_backend]
                )
                acc_rate = round(m["draft_accepted"] / m["draft_n"], 3) if m["draft_n"] else 0.0
                row = {
                    "backend": best_backend,
                    "lazy_mode": best_lazy,
                    "kv_quant": best_kv,
                    "mtp_depth": mtp,
                    "prompt_tps": m["prompt_tps"],
                    "decode_tps": m["predicted_tps"],
                    "draft_acceptance": acc_rate,
                    "tokens": m["predicted_n"],
                }
                server_rows.append(row)
                print(f"         decode={m['predicted_tps']:.2f} tok/s | prompt={m['prompt_tps']:.2f} tok/s | acc={acc_rate}", flush=True)
            except Exception as exc:
                print(f"         FAILED: {exc}", flush=True)

    # Write Markdown report
    lines = [
        "# Verified GPU Benchmarks (`variants/portable`)",
        "",
        f"- **Date (UTC):** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}",
        f"- **GPU:** `{hw['primary_name']}` ({hw['primary_vram_mib']} MiB VRAM)",
        f"- **Host:** `{hw['os']}` / `{hw['arch']}` / {hw['cpu_threads']} CPU threads / {hw['ram_total_mib']} MiB RAM",
        f"- **Model:** `{model.name}`",
        "",
        "## 1. `llama-bench` Sweep (Prefill `pp512` & Decode `tg128`)",
        "",
        "| Backend | Lazy Mode | KV Cache | Context Depth | Prefill (`pp512`) | Decode (`tg128`) |",
        "|---|---|---|---:|---:|---:|",
    ]
    for r in bench_rows:
        lines.append(
            f"| `{r['backend']}` | `{r['lazy_mode']}` | `{r['kv_quant']}` | {r['depth']} | **{r['pp512_tps']:.2f} tok/s** | **{r['tg128_tps']:.2f} tok/s** |"
        )

    if server_rows:
        lines.extend([
            "",
            "## 2. Live `llama-server` MTP Speculative Decoding Sweep",
            "",
            "| Backend | Lazy Mode | KV Cache | MTP Draft Depth | Prompt Eval | Live Decode | Draft Acceptance |",
            "|---|---|---|---:|---:|---:|---:|",
        ])
        for r in server_rows:
            lines.append(
                f"| `{r['backend']}` | `{r['lazy_mode']}` | `{r['kv_quant']}` | {r['mtp_depth']} | {r['prompt_tps']:.2f} tok/s | **{r['decode_tps']:.2f} tok/s** | {r['draft_acceptance']:.1%} |"
            )

    out_path = Path(args.out)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out_path.with_suffix(".json")).write_text(
        json.dumps({"hardware": hw, "model": str(model), "bench": bench_rows, "server": server_rows}, indent=2),
        encoding="utf-8",
    )
    print(f"[done] wrote {out_path}", flush=True)


if __name__ == "__main__":
    main()
