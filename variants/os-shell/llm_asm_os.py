"""Portable llm.asm Self-Evolving Split-Pane AI OS Shell (Zero External Dependencies).

Brings the authentic alesha-pro/llm.asm Ring-0 OS experience to ANY AMD/NVIDIA
GPU host or Raspberry Pi / small device talking to an OpenAI-compatible backend:
  - Left pane:  Chat, violet [THINK] reasoning toggle, /effort, slash commands
  - Right pane: F1 Live nvtop GPU HUD + tok/s sparkline | F2 16-slot App Launcher | F3 Live Sandboxed App Canvas
  - Agent tools: inspect_os, set_theme, app_write, app_read, app_list, app_run
  - Zero external CDNs, zero pip packages (Python 3 stdlib only).

Usage:
    python variants/os-shell/llm_asm_os.py --backend http://127.0.0.1:8080 --port 8088
"""

from __future__ import annotations

import argparse
import html
import json
import os
import platform
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
PORTABLE_DIR = REPO_ROOT / "variants" / "portable"
APPS_DIR = Path(__file__).resolve().parent / "apps"

THEMES: dict[str, dict[str, str]] = {
    "default": {"bg": "#090d14", "panel": "#0f1520", "bar": "#131b29", "bdr": "#243247", "accent": "#38bdf8", "accent2": "#22d3ee", "ok": "#4ade80", "warn": "#f59e0b", "think": "#a78bfa", "txt": "#e6edf3", "mut": "#7d8ea3"},
    "cyberpunk": {"bg": "#0b0714", "panel": "#140d24", "bar": "#1c1133", "bdr": "#3a2266", "accent": "#f43f5e", "accent2": "#22d3ee", "ok": "#4ade80", "warn": "#facc15", "think": "#c084fc", "txt": "#f8fafc", "mut": "#a78bfa"},
    "matrix": {"bg": "#020a04", "panel": "#061509", "bar": "#091f0e", "bdr": "#14532d", "accent": "#22c55e", "accent2": "#4ade80", "ok": "#86efac", "warn": "#eab308", "think": "#34d399", "txt": "#dcfce7", "mut": "#4ade80"},
    "doom": {"bg": "#120707", "panel": "#1d0c0c", "bar": "#281111", "bdr": "#5c1d1d", "accent": "#ef4444", "accent2": "#f97316", "ok": "#fbbf24", "warn": "#f59e0b", "think": "#fb7185", "txt": "#fee2e2", "mut": "#fca5a5"},
    "amber": {"bg": "#120d04", "panel": "#1d1507", "bar": "#291e0a", "bdr": "#634510", "accent": "#f59e0b", "accent2": "#fbbf24", "ok": "#fde047", "warn": "#fb923c", "think": "#fcd34d", "txt": "#fef3c7", "mut": "#d97706"},
    "solar": {"bg": "#002b36", "panel": "#073642", "bar": "#0a4250", "bdr": "#2aa198", "accent": "#268bd2", "accent2": "#2aa198", "ok": "#859900", "warn": "#b58900", "think": "#6c71c4", "txt": "#eee8d5", "mut": "#93a1a1"},
}

DEFAULT_SYSMON_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
body{margin:0;background:#090d14;color:#e6edf3;font:13px ui-monospace,monospace;padding:16px}
h2{color:#38bdf8;margin:0 0 12px;font-size:15px}
.card{background:#0f1520;border:1px solid #243247;border-radius:6px;padding:12px;margin-bottom:10px}
.bar{height:10px;background:#1e293b;border-radius:4px;overflow:hidden;margin-top:6px}
.fill{height:100%;background:linear-gradient(90deg,#38bdf8,#4ade80);transition:width .3s}
canvas{width:100%;height:110px;background:#05080f;border:1px solid #1e293b;border-radius:4px}
</style></head><body>
<h2>SYSMON :: Built-in Sandbox App</h2>
<div class="card"><div>Live Canvas Frame Rate: <b id="fps">--</b> Hz</div>
<div class="bar"><div id="bar" class="fill" style="width:40%"></div></div></div>
<canvas id="c" width="420" height="110"></canvas>
<script>
const c=document.getElementById('c'),x=c.getContext('2d');let t=0,n=0,lt=performance.now();
function loop(now){
  t+=0.05; n++;
  if(now-lt>500){document.getElementById('fps').textContent=((n*1000)/(now-lt)).toFixed(1);
    document.getElementById('bar').style.width=(45+35*Math.sin(t))+'%'; n=0; lt=now;}
  x.fillStyle='#05080f'; x.fillRect(0,0,c.width,c.height);
  x.strokeStyle='#38bdf8'; x.lineWidth=2; x.beginPath();
  for(let i=0;i<c.width;i+=3){const y=55+Math.sin(i*0.04+t)*32*Math.cos(i*0.01-t*0.5); i?x.lineTo(i,y):x.moveTo(i,y);}
  x.stroke(); requestAnimationFrame(loop);
}
requestAnimationFrame(loop);
</script></body></html>"""

TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "inspect_os",
            "description": "Inspect live llm.asm OS state: active theme, GPU hardware telemetry, backend URL, active pane/app, and installed sandbox apps.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_theme",
            "description": "Instantly switch the live llm.asm OS UI theme.",
            "parameters": {
                "type": "object",
                "properties": {
                    "preset": {"type": "string", "enum": list(THEMES.keys())},
                    "accent": {"type": "string", "description": "Optional hex color override e.g. #38bdf8"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "app_write",
            "description": "Create or hot-reload an interactive HTML5/Canvas/JS app into the 16-slot llm.asm App FS and optionally open it live in the right pane.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Short lowercase app name (alphanumeric, -, _)"},
                    "code": {"type": "string", "description": "Self-contained HTML/CSS/JS document (no external CDNs)"},
                    "open": {"type": "boolean", "description": "Open app immediately in right pane F3", "default": True},
                },
                "required": ["name", "code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "app_read",
            "description": "Read the source code of an installed app.",
            "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "app_list",
            "description": "List all installed sandbox apps in the App FS.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "app_run",
            "description": "Switch the right pane (F3) to run an installed app.",
            "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "app_delete",
            "description": "Delete a non-built-in app from the 16-slot App FS to free a slot.",
            "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
        },
    },
]

SYSTEM_PROMPT = (
    "You are Qwen4 running inside the portable llm.asm self-evolving AI OS. "
    "You can call tools to inspect the OS (inspect_os), change the live theme (set_theme), "
    "and write/hot-reload interactive self-contained HTML5/Canvas/JS apps into the right pane "
    "(app_write, app_read, app_list, app_run). Keep apps self-contained with zero external CDNs. "
    "Be concise, direct, and technically sharp."
)


class OSState:
    def __init__(self, backend_url: str, backend_label: str, api_key: str) -> None:
        self.backend_url = backend_url.rstrip("/")
        self.backend_label = backend_label
        self.api_key = api_key
        self.lock = threading.Lock()
        self.theme_name = "default"
        self.theme = dict(THEMES["default"])
        self.active_pane = "hud"  # hud | apps | run
        self.active_app = "sysmon"
        self.effort = "low"
        self.tools_enabled = True
        self.tps_history: list[float] = []
        self.last_stats: dict[str, Any] = {"decode_tps": 0.0, "prompt_tps": 0.0, "ttft_ms": 0.0, "tokens": 0}
        self._hw_cache: dict[str, Any] = {}
        self._hw_ts = 0.0
        APPS_DIR.mkdir(parents=True, exist_ok=True)
        sysmon = APPS_DIR / "sysmon.html"
        if not sysmon.exists():
            sysmon.write_text(DEFAULT_SYSMON_HTML, encoding="utf-8")

    @staticmethod
    def _clean_name(name: str) -> str:
        clean = re.sub(r"[^a-zA-Z0-9_-]", "", (name or "").strip().lower())[:32]
        if not clean:
            raise ValueError("Invalid app name")
        return clean

    def list_apps(self) -> list[dict[str, Any]]:
        out = []
        for p in sorted(APPS_DIR.glob("*.html"))[:16]:
            st = p.stat()
            out.append({"name": p.stem, "bytes": st.st_size, "mtime": int(st.st_mtime)})
        return out

    def write_app(self, name: str, code: str, open_now: bool = True) -> dict[str, Any]:
        clean = self._clean_name(name)
        if not code or not code.strip():
            raise ValueError("Empty app code")
        if len(code.encode("utf-8")) > 256 * 1024:
            raise ValueError("App exceeds 256 KiB sandbox limit")
        with self.lock:
            target = APPS_DIR / f"{clean}.html"
            existing = self.list_apps()
            if len(existing) >= 16 and not target.exists():
                raise ValueError("App FS full (16 slots max; delete an unused app first)")
            tmp = APPS_DIR / f".{clean}.{threading.get_ident()}.tmp"
            tmp.write_text(code, encoding="utf-8")
            tmp.replace(target)
            if open_now:
                self.active_app = clean
                self.active_pane = "run"
            size = target.stat().st_size
        return {"ok": True, "name": clean, "bytes": size, "opened": open_now}

    def read_app(self, name: str) -> str:
        clean = self._clean_name(name)
        target = APPS_DIR / f"{clean}.html"
        if not target.exists():
            raise FileNotFoundError(f"App '{clean}' not found")
        return target.read_text(encoding="utf-8")

    def delete_app(self, name: str) -> bool:
        clean = self._clean_name(name)
        if clean == "sysmon":
            return False
        target = APPS_DIR / f"{clean}.html"
        if target.exists():
            target.unlink()
            with self.lock:
                if self.active_app == clean:
                    self.active_app = "sysmon"
            return True
        return False

    def set_theme(self, preset: str | None = None, accent: str | None = None) -> dict[str, Any]:
        with self.lock:
            if preset and preset in THEMES:
                self.theme_name = preset
                self.theme = dict(THEMES[preset])
            if accent and re.fullmatch(r"#[0-9a-fA-F]{6}", accent):
                self.theme["accent"] = accent
            return {"theme_name": self.theme_name, "theme": dict(self.theme)}

    def reset(self) -> None:
        with self.lock:
            self.theme_name = "default"
            self.theme = dict(THEMES["default"])
            self.active_pane = "hud"
            self.active_app = "sysmon"
            self.effort = "low"
            self.tools_enabled = True

    def get_hardware(self) -> dict[str, Any]:
        now = time.time()
        with self.lock:
            if self._hw_cache and (now - self._hw_ts) < 30.0:
                return dict(self._hw_cache)
        hw: dict[str, Any] = {
            "primary_vendor": "unknown",
            "primary_name": platform.processor() or platform.machine(),
            "primary_vram_mib": 0,
            "primary_vram_free_mib": 0,
            "ram_total_mib": 0,
            "cpu_threads": os.cpu_count() or 1,
        }
        try:
            if str(PORTABLE_DIR) not in sys.path:
                sys.path.insert(0, str(PORTABLE_DIR))
            import probe_gpu
            hw = probe_gpu.probe_all(include_vulkan_bench=False)
        except Exception:
            pass
        with self.lock:
            self._hw_cache = hw
            self._hw_ts = now
        return dict(hw)

    def backend_health(self) -> dict[str, Any]:
        headers = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            req = urllib.request.Request(f"{self.backend_url}/health", headers=headers)
            with urllib.request.urlopen(req, timeout=2.5) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace") or "{}")
                return {"online": resp.status == 200, "status": data.get("status", "ok")}
        except Exception as exc:
            return {"online": False, "status": str(exc)}

    def get_telemetry(self) -> dict[str, Any]:
        hw = self.get_hardware()
        health = self.backend_health()
        # HIP free-VRAM ignores a live Vulkan allocation, so it would draw an
        # empty bar while Qwen4 is resident. Report that case separately.
        vram_free = None if health["online"] else hw.get("primary_vram_free_mib", 0)
        with self.lock:
            return {
                "backend_url": self.backend_url,
                "backend_label": self.backend_label,
                "backend_online": health["online"],
                "backend_status": health["status"],
                "gpu_vendor": hw.get("primary_vendor", "unknown"),
                "gpu_name": hw.get("primary_name", "Unknown GPU"),
                "vram_total_mib": hw.get("primary_vram_mib", 0),
                "vram_free_mib": vram_free,
                "vram_accounting": "model-resident" if health["online"] else "driver",
                "ram_total_mib": hw.get("ram_total_mib", 0),
                "cpu_threads": hw.get("cpu_threads", 0),
                "theme_name": self.theme_name,
                "theme": dict(self.theme),
                "active_pane": self.active_pane,
                "active_app": self.active_app,
                "effort": self.effort,
                "tools_enabled": self.tools_enabled,
                "apps": self.list_apps(),
                "tps_history": list(self.tps_history[-40:]),
                "last_stats": dict(self.last_stats),
            }

    def execute_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            if name == "inspect_os":
                return self.get_telemetry()
            if name == "set_theme":
                return self.set_theme(arguments.get("preset"), arguments.get("accent"))
            if name == "app_write":
                return self.write_app(
                    str(arguments.get("name", "")),
                    str(arguments.get("code", "")),
                    bool(arguments.get("open", True)),
                )
            if name == "app_read":
                return {"name": arguments.get("name"), "code": self.read_app(str(arguments.get("name", "")))}
            if name == "app_list":
                return {"apps": self.list_apps()}
            if name == "app_run":
                clean = self._clean_name(str(arguments.get("name", "")))
                if not (APPS_DIR / f"{clean}.html").exists():
                    return {"ok": False, "error": f"App '{clean}' not found"}
                with self.lock:
                    self.active_app = clean
                    self.active_pane = "run"
                return {"ok": True, "running": clean}
            if name == "app_delete":
                deleted = self.delete_app(str(arguments.get("name", "")))
                return {"ok": deleted, "deleted": arguments.get("name")}
            return {"ok": False, "error": f"Unknown tool: {name}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}


def parse_xml_tool_calls(text: str) -> list[dict[str, Any]]:
    """Fallback parser for Qwen XML <tool_call><function=NAME><parameter=K>V</parameter></function></tool_call>."""
    calls: list[dict[str, Any]] = []
    for idx, block in enumerate(re.findall(r"<tool_call>(.*?)</tool_call>", text, flags=re.DOTALL)):
        m_fn = re.search(r"<function=([^>]+)>", block)
        if not m_fn:
            # Try JSON inside <tool_call>
            try:
                obj = json.loads(block.strip())
                if isinstance(obj, dict) and "name" in obj:
                    calls.append({"id": f"xml_{idx}", "name": obj["name"], "arguments": obj.get("arguments", {})})
            except Exception:
                pass
            continue
        fn_name = m_fn.group(1).strip()
        params: dict[str, Any] = {}
        for k, v in re.findall(r"<parameter=([^>]+)>(.*?)</parameter>", block, flags=re.DOTALL):
            val = v.strip()
            if val.lower() in ("true", "false"):
                params[k.strip()] = val.lower() == "true"
            else:
                params[k.strip()] = val
        calls.append({"id": f"xml_{idx}", "name": fn_name, "arguments": params})
    return calls


UI_HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>llm.asm :: Portable Self-Evolving AI OS</title>
<style>
:root{--bg:#090d14;--panel:#0f1520;--bar:#131b29;--bdr:#243247;--accent:#38bdf8;--accent2:#22d3ee;--ok:#4ade80;--warn:#f59e0b;--think:#a78bfa;--txt:#e6edf3;--mut:#7d8ea3}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--txt);font:13px/1.5 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;height:100vh;display:flex;flex-direction:column;overflow:hidden}
header{background:var(--bar);border-bottom:2px solid var(--accent);padding:8px 14px;display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.brand{font-size:17px;font-weight:700;color:var(--accent);letter-spacing:.6px}
.pill{font-size:11px;padding:2px 7px;border:1px solid var(--accent);border-radius:4px;color:var(--accent2);background:rgba(56,189,248,.08)}
.pill.ok{border-color:var(--ok);color:var(--ok)}
.pill.err{border-color:#ef4444;color:#ef4444}
.hdr-right{margin-left:auto;display:flex;gap:8px;align-items:center;font-size:11px}
.tabs{display:flex;gap:6px}
.tab{background:var(--panel);border:1px solid var(--bdr);color:var(--mut);padding:4px 10px;border-radius:4px;cursor:pointer;font:inherit;font-size:11px}
.tab.active{border-color:var(--accent);color:var(--txt);background:rgba(56,189,248,.14)}
.split{flex:1;display:grid;grid-template-columns:1.15fr .85fr;min-height:0}
@media(max-width:900px){.split{grid-template-columns:1fr;grid-template-rows:1fr 1fr}}
.left{display:flex;flex-direction:column;border-right:1px solid var(--bdr);min-height:0}
.right{display:flex;flex-direction:column;background:var(--panel);min-height:0}
#log{flex:1;overflow-y:auto;padding:12px;display:flex;flex-direction:column;gap:10px}
.msg{padding:10px 12px;border-radius:6px;border:1px solid var(--bdr);white-space:pre-wrap;word-break:break-word}
.msg.user{background:rgba(56,189,248,.09);border-color:var(--accent);align-self:flex-end;max-width:88%}
.msg.asst{background:var(--panel)}
.msg.sys{background:rgba(245,158,11,.08);border-color:var(--warn);font-size:12px}
.role{font-size:10px;font-weight:700;margin-bottom:4px;letter-spacing:.6px;color:var(--accent)}
.user .role{color:var(--ok)}
.think{color:var(--think);background:rgba(167,139,250,.08);border-left:2px solid var(--think);padding:6px 8px;margin-bottom:6px;font-size:12px;white-space:pre-wrap}
.tool{color:var(--warn);background:rgba(245,158,11,.08);border-left:2px solid var(--warn);padding:5px 8px;margin:4px 0;font-size:11px}
.meta{margin-top:6px;font-size:11px;color:var(--warn)}
.composer{background:var(--bar);border-top:1px solid var(--bdr);padding:8px 10px;display:flex;gap:8px;align-items:flex-end}
textarea{flex:1;background:var(--bg);color:var(--txt);border:1px solid var(--bdr);border-radius:5px;padding:8px;font:inherit;resize:none;min-height:38px;max-height:110px;outline:none}
textarea:focus{border-color:var(--accent)}
button,select{background:var(--panel);color:var(--txt);border:1px solid var(--bdr);border-radius:5px;padding:7px 10px;font:inherit;cursor:pointer;font-size:12px}
button.pri{border-color:var(--accent);background:rgba(56,189,248,.18);font-weight:700}
button:disabled{opacity:.45;cursor:not-allowed}
.pane-body{flex:1;overflow-y:auto;padding:12px;display:none;flex-direction:column;gap:10px}
.pane-body.active{display:flex}
.hud-grid{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.stat{background:var(--bg);border:1px solid var(--bdr);border-radius:6px;padding:9px}
.stat .k{font-size:10px;color:var(--mut);text-transform:uppercase}
.stat .v{font-size:15px;font-weight:700;color:var(--accent2);margin-top:2px}
.vbar{height:8px;background:#1e293b;border-radius:4px;overflow:hidden;margin-top:6px}
.vfill{height:100%;background:linear-gradient(90deg,var(--accent),var(--ok))}
#spark{width:100%;height:110px;background:var(--bg);border:1px solid var(--bdr);border-radius:6px}
.app-row{display:flex;align-items:center;justify-content:space-between;background:var(--bg);border:1px solid var(--bdr);border-radius:6px;padding:8px 10px;gap:8px}
iframe#sandbox{flex:1;width:100%;border:1px solid var(--bdr);border-radius:6px;background:#000;min-height:320px}
</style></head><body>
<header>
  <span class="brand">llm.asm</span>
  <span class="pill" id="pBackend">PORTABLE OS</span>
  <span class="pill" id="pHealth">CONNECTING...</span>
  <span class="pill" id="pGpu">GPU</span>
  <div class="hdr-right">
    <div class="tabs">
      <button class="tab active" id="tHud" onclick="setPane('hud')">F1 HUD</button>
      <button class="tab" id="tApps" onclick="setPane('apps')">F2 APPS</button>
      <button class="tab" id="tRun" onclick="setPane('run')">F3 CANVAS</button>
    </div>
  </div>
</header>
<div class="split">
  <section class="left">
    <main id="log"><div class="msg sys"><div class="role">LLM.ASM :: PORTABLE OS SHELL</div>Commands: /effort off|low|high|xhigh · /theme default|cyberpunk|matrix|doom|amber|solar · /hud · /apps · /clear · /reset · /help
Ask Qwen4 to inspect the OS, switch themes, or build &amp; hot-reload a live HTML5 Canvas app into F3!</div></main>
    <div class="composer">
      <textarea id="inp" rows="1" placeholder="Ask Qwen4 or type /help... (Enter to send)"></textarea>
      <select id="effort" title="Reasoning effort">
        <option value="off">off</option><option value="low" selected>low</option><option value="high">high</option><option value="xhigh">xhigh</option>
      </select>
      <button id="go" class="pri">Send</button>
    </div>
  </section>
  <aside class="right">
    <div class="pane-body active" id="pane-hud">
      <div class="hud-grid">
        <div class="stat"><div class="k">GPU Hardware</div><div class="v" id="hGpu">--</div></div>
        <div class="stat"><div class="k">Backend</div><div class="v" id="hBack">--</div></div>
        <div class="stat"><div class="k">VRAM Budget</div><div class="v" id="hVram">--</div><div class="vbar"><div class="vfill" id="hVbar" style="width:0%"></div></div></div>
        <div class="stat"><div class="k">Host RAM / Threads</div><div class="v" id="hRam">--</div></div>
        <div class="stat"><div class="k">Live Decode Speed</div><div class="v" id="hTps">-- tok/s</div></div>
        <div class="stat"><div class="k">Theme / Effort</div><div class="v" id="hMeta">default / low</div></div>
      </div>
      <div class="stat"><div class="k">Decode tok/s Sparkline</div><canvas id="spark" width="460" height="110"></canvas></div>
    </div>
    <div class="pane-body" id="pane-apps">
      <div style="display:flex;justify-content:space-between;align-items:center">
        <b style="color:var(--accent)">16-Slot App FS</b>
        <button onclick="pollTelemetry()">Refresh</button>
      </div>
      <div id="appList" style="display:flex;flex-direction:column;gap:8px"></div>
    </div>
    <div class="pane-body" id="pane-run">
      <div style="display:flex;justify-content:space-between;align-items:center">
        <b style="color:var(--accent)" id="runTitle">App: sysmon</b>
        <button onclick="reloadApp()">Reload</button>
      </div>
      <iframe id="sandbox" sandbox="allow-scripts"></iframe>
    </div>
  </aside>
</div>
<script>
const log=document.getElementById('log'),inp=document.getElementById('inp'),go=document.getElementById('go'),effSel=document.getElementById('effort');
let history=[],busy=false,currentApp='sysmon',currentPane='hud',appRev=0;

function applyTheme(t){
  if(!t)return;
  const r=document.documentElement.style;
  for(const[k,v]of Object.entries(t))r.setProperty('--'+k,v);
}
function setPane(p){
  currentPane=p;
  for(const id of ['hud','apps','run']){
    document.getElementById('pane-'+id).classList.toggle('active',id===p);
    document.getElementById('t'+id[0].toUpperCase()+id.slice(1)).classList.toggle('active',id===p);
  }
  if(p==='run')reloadApp();
}
function reloadApp(){
  appRev++;
  document.getElementById('runTitle').textContent='App: '+currentApp;
  document.getElementById('sandbox').src='/apps/'+encodeURIComponent(currentApp)+'?r='+appRev;
}
function addMsg(cls,lbl,txt){
  const d=document.createElement('div');d.className='msg '+cls;
  const r=document.createElement('div');r.className='role';r.textContent=lbl;
  const b=document.createElement('div');b.textContent=txt;
  d.append(r,b);log.append(d);log.scrollTop=log.scrollHeight;return{d,b};
}
function drawSpark(arr){
  const c=document.getElementById('spark'),x=c.getContext('2d');
  x.clearRect(0,0,c.width,c.height);
  if(!arr||arr.length<1)return;
  const max=Math.max(10,...arr)*1.15;
  x.strokeStyle=getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()||'#38bdf8';
  x.lineWidth=2;x.beginPath();
  arr.forEach((v,i)=>{
    const px=arr.length===1?c.width/2:(i/(arr.length-1))*(c.width-16)+8;
    const py=c.height-10-(v/max)*(c.height-20);
    i?x.lineTo(px,py):x.moveTo(px,py);
  });
  x.stroke();
}
async function pollTelemetry(){
  try{
    const r=await fetch('/api/telemetry');const d=await r.json();
    applyTheme(d.theme);
    document.getElementById('pBackend').textContent=(d.backend_label||'GPU').toUpperCase();
    const ph=document.getElementById('pHealth');
    ph.textContent=d.backend_online?'ONLINE':'OFFLINE';
    ph.className='pill '+(d.backend_online?'ok':'err');
    document.getElementById('pGpu').textContent=d.gpu_name||'GPU';
    document.getElementById('hGpu').textContent=d.gpu_name||'--';
    document.getElementById('hBack').textContent=d.backend_label+' ('+(d.backend_online?'ok':'down')+')';
    const tot=d.vram_total_mib||0,free=d.vram_free_mib;
    if(d.vram_accounting==='model-resident'){
      document.getElementById('hVram').textContent=tot?`${tot} MiB · model on GPU`:'model on GPU';
      document.getElementById('hVbar').style.width='100%';
    }else{
      const used=Math.max(0,tot-(free||0));
      document.getElementById('hVram').textContent=tot?`${used} / ${tot} MiB`:'N/A';
      document.getElementById('hVbar').style.width=tot?Math.min(100,Math.round(used*100/tot))+'%':'0%';
    }
    document.getElementById('hRam').textContent=`${Math.round((d.ram_total_mib||0)/1024)} GiB / ${d.cpu_threads}T`;
    document.getElementById('hTps').textContent=`${(d.last_stats?.decode_tps||0).toFixed(1)} tok/s`;
    document.getElementById('hMeta').textContent=`${d.theme_name} / ${effSel.value}`;
    drawSpark(d.tps_history||[]);
    const list=document.getElementById('appList');list.innerHTML='';
    (d.apps||[]).forEach((a,i)=>{
      const row=document.createElement('div');row.className='app-row';
      const label=document.createElement('span');
      const num=document.createElement('b');num.textContent=`${i+1}. `;
      const nm=document.createTextNode(`${a.name} `);
      const sz=document.createElement('small');sz.style.color='var(--mut)';sz.textContent=`(${a.bytes} B)`;
      label.append(num,nm,sz);
      const actions=document.createElement('div');actions.style.display='flex';actions.style.gap='6px';
      const btn=document.createElement('button');btn.textContent='Run';btn.className='pri';
      btn.onclick=()=>{currentApp=a.name;setPane('run');};
      actions.append(btn);
      if(a.name!=='sysmon'){
        const del=document.createElement('button');del.textContent='Del';
        del.onclick=async()=>{await fetch('/api/apps/delete',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:a.name})});pollTelemetry();};
        actions.append(del);
      }
      row.append(label,actions);list.append(row);
    });
  }catch(_){}
}
async function handleSlash(t){
  const parts=t.trim().split(/\s+/),cmd=parts[0].toLowerCase();
  if(cmd==='/clear'){history=[];log.innerHTML='';addMsg('sys','SYSTEM','Chat cleared.');return true;}
  if(cmd==='/reset'){history=[];await fetch('/api/reset',{method:'POST'});effSel.value='low';setPane('hud');await pollTelemetry();addMsg('sys','SYSTEM','OS reset to defaults.');return true;}
  if(cmd==='/hud'){setPane('hud');return true;}
  if(cmd==='/apps'){setPane('apps');return true;}
  if(cmd==='/effort'&&parts[1]){effSel.value=parts[1];addMsg('sys','SYSTEM','Reasoning effort set to '+parts[1]);return true;}
  if(cmd==='/theme'&&parts[1]){await fetch('/api/theme',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({preset:parts[1]})});await pollTelemetry();addMsg('sys','SYSTEM','Theme set to '+parts[1]);return true;}
  if(cmd==='/help'){addMsg('sys','HELP','/effort off|low|high|xhigh\n/theme default|cyberpunk|matrix|doom|amber|solar\n/hud | /apps | /clear | /reset\nKeys: F1 HUD, F2 Apps, F3 Canvas');return true;}
  return false;
}
async function send(){
  const t=inp.value.trim();if(!t||busy)return;
  inp.value='';
  if(t.startsWith('/')&&await handleSlash(t))return;
  busy=true;go.disabled=true;
  history.push({role:'user',content:t});addMsg('user','YOU',t);
  const ui=addMsg('asst','QWEN4','...');
  try{
    const res=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({messages:history,effort:effSel.value})});
    const d=await res.json();
    if(!res.ok)throw Error(d.error||'HTTP '+res.status);
    ui.b.innerHTML='';
    if(d.reasoning){const th=document.createElement('div');th.className='think';th.textContent='[THINK]\n'+d.reasoning;ui.b.append(th);}
    if(d.tool_events&&d.tool_events.length){
      d.tool_events.forEach(ev=>{const td=document.createElement('div');td.className='tool';td.textContent=`[TOOL] ${ev.name}(${JSON.stringify(ev.arguments)}) -> ${JSON.stringify(ev.result).slice(0,180)}`;ui.b.append(td);});
    }
    const ans=document.createElement('div');ans.textContent=d.content||'';ui.b.append(ans);
    const meta=document.createElement('div');meta.className='meta';
    meta.textContent=`[${d.stats?.tokens||0} tok | ${(d.stats?.decode_tps||0).toFixed(1)} tok/s | ${(d.stats?.wall_s||0).toFixed(2)}s]`;
    ui.d.append(meta);
    history.push({role:'assistant',content:d.content||''});
    if(d.ui_sync){
      applyTheme(d.ui_sync.theme);
      if(d.ui_sync.active_app)currentApp=d.ui_sync.active_app;
      if(d.ui_sync.active_pane)setPane(d.ui_sync.active_pane);
    }
    pollTelemetry();
  }catch(e){ui.b.textContent='Error: '+e.message;}
  finally{busy=false;go.disabled=false;inp.focus();log.scrollTop=log.scrollHeight;}
}
go.onclick=send;
inp.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();send();}};
window.addEventListener('keydown',e=>{
  if(e.key==='F1'){e.preventDefault();setPane('hud');}
  else if(e.key==='F2'){e.preventDefault();setPane('apps');}
  else if(e.key==='F3'){e.preventDefault();setPane('run');}
});
pollTelemetry();setInterval(pollTelemetry,3000);
</script></body></html>"""


def make_handler(state: OSState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            pass

        def _send_json(self, code: int, payload: Any) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> dict[str, Any]:
            n = int(self.headers.get("Content-Length", "0") or 0)
            raw = self.rfile.read(min(n, 4 * 1024 * 1024))
            return json.loads(raw.decode("utf-8") or "{}")

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == "/" or path == "/index.html":
                raw = UI_HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            if path == "/health":
                self._send_json(200, {"status": "ok", "backend": state.backend_health()})
                return
            if path == "/api/telemetry":
                self._send_json(200, state.get_telemetry())
                return
            if path == "/api/apps":
                self._send_json(200, {"apps": state.list_apps()})
                return
            if path.startswith("/apps/"):
                name = path[len("/apps/"):].strip("/")
                try:
                    code = state.read_app(name)
                    raw = code.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Security-Policy", "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; form-action 'none'")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                except Exception as exc:
                    self._send_json(404, {"error": str(exc)})
                return
            self._send_json(404, {"error": "not found"})

        def do_POST(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == "/api/reset":
                state.reset()
                self._send_json(200, {"ok": True})
                return
            if path == "/api/theme":
                body = self._read_json()
                self._send_json(200, state.set_theme(body.get("preset"), body.get("accent")))
                return
            if path == "/api/apps/delete":
                body = self._read_json()
                ok = state.delete_app(str(body.get("name", "")))
                self._send_json(200 if ok else 400, {"ok": ok})
                return
            if path == "/api/chat":
                self._handle_chat()
                return
            self._send_json(404, {"error": "not found"})

        def _call_backend(self, messages: list[dict[str, Any]], effort: str, max_tokens: int) -> dict[str, Any]:
            headers = {"Content-Type": "application/json"}
            if state.api_key:
                headers["Authorization"] = f"Bearer {state.api_key}"
            payload: dict[str, Any] = {
                "model": "qwen4",
                "messages": messages,
                "max_tokens": max_tokens,
                "stream": False,
            }
            if state.tools_enabled:
                payload["tools"] = TOOL_DEFINITIONS
                payload["tool_choice"] = "auto"
            if effort == "off":
                payload["chat_template_kwargs"] = {"enable_thinking": False}
            else:
                payload["chat_template_kwargs"] = {"reasoning_effort": effort}
            req = urllib.request.Request(
                f"{state.backend_url}/v1/chat/completions",
                data=json.dumps(payload).encode("utf-8"),
                headers=headers,
            )
            with urllib.request.urlopen(req, timeout=300) as resp:
                return json.loads(resp.read().decode("utf-8"))

        def _handle_chat(self) -> None:
            try:
                body = self._read_json()
                user_msgs = body.get("messages") or []
                effort = str(body.get("effort") or state.effort)
                max_tokens = int(body.get("max_tokens") or 1024)
                with state.lock:
                    state.effort = effort

                messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}] + user_msgs
                tool_events: list[dict[str, Any]] = []
                reasoning_parts: list[str] = []
                final_content = ""
                total_tokens = 0
                decode_tps = 0.0
                prompt_tps = 0.0
                t0 = time.perf_counter()

                for _step in range(6):
                    resp = self._call_backend(messages, effort, max_tokens)
                    timings = resp.get("timings") or {}
                    if timings.get("predicted_n"):
                        total_tokens += int(timings["predicted_n"])
                    if timings.get("predicted_per_second"):
                        decode_tps = float(timings["predicted_per_second"])
                    if timings.get("prompt_per_second"):
                        prompt_tps = float(timings["prompt_per_second"])

                    msg = resp["choices"][0]["message"]
                    if msg.get("reasoning_content"):
                        reasoning_parts.append(str(msg["reasoning_content"]))
                    content = str(msg.get("content") or "")

                    # Standard OpenAI tool_calls or Qwen XML fallback
                    calls = []
                    if msg.get("tool_calls"):
                        for tc in msg["tool_calls"]:
                            fn = tc.get("function") or {}
                            raw_args = fn.get("arguments") or "{}"
                            try:
                                parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                            except Exception:
                                parsed_args = {}
                            calls.append({"id": tc.get("id", "tc_0"), "name": fn.get("name", ""), "arguments": parsed_args})
                    elif "<tool_call>" in content:
                        calls = parse_xml_tool_calls(content)

                    if not calls:
                        final_content = content
                        break

                    if not msg.get("tool_calls"):
                        msg = {
                            "role": "assistant",
                            "content": "",
                            "tool_calls": [
                                {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": json.dumps(c["arguments"])}}
                                for c in calls
                            ],
                        }
                    messages.append(msg)
                    for c in calls:
                        res = state.execute_tool(c["name"], c["arguments"])
                        tool_events.append({"name": c["name"], "arguments": c["arguments"], "result": res})
                        messages.append({
                            "role": "tool",
                            "tool_call_id": c["id"],
                            "name": c["name"],
                            "content": json.dumps(res),
                        })
                if not final_content and tool_events:
                    final_content = "Completed requested tool actions."

                wall_s = time.perf_counter() - t0
                if decode_tps <= 0 and total_tokens > 0 and wall_s > 0:
                    decode_tps = total_tokens / wall_s
                with state.lock:
                    if decode_tps > 0:
                        state.tps_history.append(round(decode_tps, 2))
                        state.tps_history = state.tps_history[-60:]
                    state.last_stats = {
                        "decode_tps": round(decode_tps, 2),
                        "prompt_tps": round(prompt_tps, 2),
                        "tokens": total_tokens,
                        "wall_s": round(wall_s, 3),
                    }
                    ui_sync = {
                        "theme_name": state.theme_name,
                        "theme": dict(state.theme),
                        "active_pane": state.active_pane,
                        "active_app": state.active_app,
                    }

                self._send_json(200, {
                    "content": final_content,
                    "reasoning": "\n".join(reasoning_parts),
                    "tool_events": tool_events,
                    "stats": state.last_stats,
                    "ui_sync": ui_sync,
                })
            except urllib.error.URLError as exc:
                self._send_json(502, {"error": f"Backend unreachable at {state.backend_url}: {exc}"})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="Portable llm.asm Self-Evolving AI OS Shell")
    parser.add_argument("--backend", default="http://127.0.0.1:8080", help="OpenAI-compatible GPU server URL")
    parser.add_argument("--backend-label", default="portable-gpu", help="Display label for HUD")
    parser.add_argument("--host", default="127.0.0.1", help="Listen address (0.0.0.0 for LAN)")
    parser.add_argument("--port", type=int, default=8088, help="OS shell HTTP port")
    parser.add_argument("--api-key", default=os.environ.get("LLM_ASM_API_KEY", ""), help="Optional Bearer token for backend (or LLM_ASM_API_KEY)")
    args = parser.parse_args()

    state = OSState(args.backend, args.backend_label, args.api_key)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(state))
    disp = "127.0.0.1" if args.host == "0.0.0.0" else args.host
    print(f"[llm.asm OS] listening on http://{disp}:{args.port} -> backend {args.backend}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
