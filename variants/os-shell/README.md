# Variant 2: Portable `llm.asm` Self-Evolving Split-Pane AI OS

Brings the full `alesha-pro/llm.asm` Ring-0 OS experience to **any AMD or NVIDIA GPU** (or a **Raspberry Pi** connected to a GPU host over LAN) with **zero external dependencies** (Python 3 standard library only, zero CDNs).

## Features
- **Left Pane:** Persistent chat, violet `[THINK]` reasoning viewer, `/effort off|low|high|xhigh`, `/theme`, `/clear`, `/reset`, `/help`, live `tok/s` telemetry.
- **Right Pane (`F1` / `F2` / `F3`):**
  - `F1` **Live `nvtop` GPU HUD:** GPU model, VRAM usage bar, host RAM/threads, backend status, live `tok/s` sparkline.
  - `F2` **16-Slot App Launcher:** Persistent sandboxed app store (`apps/`), preloaded with `sysmon`.
  - `F3` **Live Sandboxed App Canvas:** Runs AI-generated interactive HTML5/Canvas/JS apps inside a strict `sandbox="allow-scripts"` iframe with atomic hot-reload.
- **Native Agent Tool Loop:** `inspect_os`, `set_theme`, `app_write`, `app_read`, `app_list`, `app_run` (works with both OpenAI `tool_calls` and Qwen XML `<tool_call>`).

## Quick Start

```powershell
# Option A: One command (starts Qwen4 GPU server + OS UI together)
.\variants\portable\deploy.ps1 -WithOsUi

# Option B: Connect OS UI to an existing local or LAN GPU server (e.g. from a Raspberry Pi)
python variants/os-shell/llm_asm_os.py --backend http://<gpu-box-ip>:8080 --host 0.0.0.0 --port 8088
```

Then open **`http://127.0.0.1:8088`** in any browser (or fullscreen Chromium kiosk on a Raspberry Pi).
