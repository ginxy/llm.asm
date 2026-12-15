"""Zero-dependency streaming terminal client for Raspberry Pi / small devices.

Talks to a local or LAN llm.asm GPU server over OpenAI HTTP/SSE:
  - Streams both [THINK] reasoning_content and final content live
  - Supports single-shot (--prompt) and multi-turn interactive REPL
  - Slash commands in REPL: /effort off|low|high|xhigh, /clear, /stats, /quit
  - Zero pip dependencies (Python 3 stdlib only).

Examples:
    python3 variants/portable/pi_client.py --host 192.168.1.50
    python3 variants/portable/pi_client.py --host 127.0.0.1 --prompt "Explain RDNA4" --effort high
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from typing import Any

VIOLET = "\033[35m"
CYAN = "\033[36m"
YELLOW = "\033[33m"
DIM = "\033[2m"
RESET = "\033[0m"


def check_health(base_url: str, api_key: str) -> bool:
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        req = urllib.request.Request(f"{base_url}/health", headers=headers)
        with urllib.request.urlopen(req, timeout=3) as resp:
            return resp.status == 200
    except Exception:
        return False


def stream_turn(
    base_url: str,
    messages: list[dict[str, str]],
    effort: str,
    max_tokens: int,
    api_key: str,
    show_think: bool,
    color: bool,
) -> tuple[str, dict[str, Any]]:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    body: dict[str, Any] = {
        "model": "qwen4",
        "max_tokens": max_tokens,
        "stream": True,
        "messages": messages,
    }
    if effort == "off":
        body["chat_template_kwargs"] = {"enable_thinking": False}
    else:
        body["chat_template_kwargs"] = {"reasoning_effort": effort}

    req = urllib.request.Request(
        f"{base_url}/v1/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
    )

    t0 = time.perf_counter()
    first_tok_t: float | None = None
    in_think = False
    acc_content: list[str] = []
    chunks = 0
    timings: dict[str, Any] = {}

    with urllib.request.urlopen(req, timeout=600) as resp:
        for raw_line in resp:
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            try:
                obj = json.loads(payload)
            except json.JSONDecodeError:
                continue
            if "timings" in obj and isinstance(obj["timings"], dict):
                timings = obj["timings"]
            choices = obj.get("choices") or []
            if not choices:
                continue
            delta = choices[0].get("delta") or {}
            rc = delta.get("reasoning_content")
            ct = delta.get("content")
            if rc:
                if first_tok_t is None:
                    first_tok_t = time.perf_counter()
                chunks += 1
                if show_think:
                    if not in_think:
                        in_think = True
                        if color:
                            sys.stdout.write(f"{VIOLET}[THINK] ")
                        else:
                            sys.stdout.write("[THINK] ")
                    sys.stdout.write(rc)
                    sys.stdout.flush()
            if ct:
                if first_tok_t is None:
                    first_tok_t = time.perf_counter()
                chunks += 1
                if in_think:
                    in_think = False
                    sys.stdout.write(f"{RESET}\n\n" if color else "\n\n")
                acc_content.append(ct)
                sys.stdout.write(ct)
                sys.stdout.flush()

    if in_think and color:
        sys.stdout.write(RESET)
    sys.stdout.write("\n")
    sys.stdout.flush()

    dt = time.perf_counter() - t0
    ttft_ms = ((first_tok_t - t0) * 1000.0) if first_tok_t else (dt * 1000.0)
    decode_tps = float(timings.get("predicted_per_second") or (chunks / dt if dt > 0 else 0.0))
    pred_n = int(timings.get("predicted_n") or chunks)
    stats = {
        "tokens": pred_n,
        "decode_tps": round(decode_tps, 2),
        "ttft_ms": round(ttft_ms, 1),
        "wall_s": round(dt, 2),
    }
    return "".join(acc_content), stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Streaming terminal client for llm.asm GPU server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--prompt", help="Single-shot prompt (omit for interactive chat)")
    parser.add_argument("--max-tokens", type=int, default=1024)
    parser.add_argument("--effort", default="low", choices=("off", "low", "high", "xhigh"))
    parser.add_argument("--api-key", default="", help="Optional Bearer API key")
    parser.add_argument("--no-think", action="store_true", help="Hide [THINK] reasoning tokens")
    parser.add_argument("--no-color", action="store_true", help="Disable ANSI colors")
    args = parser.parse_args()

    base_url = f"http://{args.host}:{args.port}"
    color = (not args.no_color) and sys.stdout.isatty()
    show_think = not args.no_think

    if not check_health(base_url, args.api_key):
        print(f"[error] llm.asm GPU server unreachable at {base_url}/health", file=sys.stderr)
        raise SystemExit(1)

    if args.prompt:
        _, stats = stream_turn(
            base_url,
            [{"role": "user", "content": args.prompt}],
            args.effort,
            args.max_tokens,
            args.api_key,
            show_think,
            color,
        )
        tag = f"[{stats['tokens']} tok | {stats['decode_tps']:.1f} tok/s | TTFT {stats['ttft_ms']:.0f} ms | {stats['wall_s']:.2f}s]"
        print(f"{DIM}{tag}{RESET}" if color else tag, file=sys.stderr)
        return

    print(f"{CYAN}llm.asm :: Thin-Client TUI{RESET} -> {base_url} (effort={args.effort})" if color else f"llm.asm :: Thin-Client TUI -> {base_url} (effort={args.effort})")
    print("Commands: /effort off|low|high|xhigh | /clear | /stats | /quit")
    history: list[dict[str, str]] = []
    effort = args.effort
    last_stats: dict[str, Any] = {}

    while True:
        try:
            user = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not user:
            continue
        if user in ("/quit", "/exit"):
            break
        if user == "/clear":
            history.clear()
            print("[cleared]")
            continue
        if user == "/stats":
            print(json.dumps(last_stats, indent=2) if last_stats else "[no turns yet]")
            continue
        if user.startswith("/effort"):
            parts = user.split()
            if len(parts) == 2 and parts[1] in ("off", "low", "high", "xhigh"):
                effort = parts[1]
                print(f"[effort={effort}]")
            else:
                print("Usage: /effort off|low|high|xhigh")
            continue

        history.append({"role": "user", "content": user})
        try:
            reply, last_stats = stream_turn(base_url, history, effort, args.max_tokens, args.api_key, show_think, color)
            history.append({"role": "assistant", "content": reply})
            tag = f"[{last_stats['tokens']} tok | {last_stats['decode_tps']:.1f} tok/s | TTFT {last_stats['ttft_ms']:.0f} ms]"
            print(f"{YELLOW}{tag}{RESET}" if color else tag)
        except Exception as exc:
            print(f"[error] {exc}", file=sys.stderr)
            history.pop()


if __name__ == "__main__":
    main()
