"""Portable GGUF model downloader for llm.asm variants.

Resolves the repository root relative to this script (no hardcoded user paths)
and offers VRAM-tiered Qwen4 presets for AMD and NVIDIA GPUs.

Examples:
    python variants/portable/fetch_model.py                     # default: qwen4-32gb (UD-Q5_K_XL)
    python variants/portable/fetch_model.py --preset qwen4-24gb # 24 GB GPU (UD-IQ4_XS)
    python variants/portable/fetch_model.py --preset qwen4-16gb # 16 GB GPU (UD-Q3_K_XL)
    python variants/portable/fetch_model.py --list
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from resolve_model import is_below_flagship

REPO_ROOT = Path(__file__).resolve().parents[2]
MODELS_ROOT = REPO_ROOT / "models"

PRESETS: dict[str, dict[str, str]] = {
    "qwen4-32gb": {
        "repo": "unsloth/Qwen4-35B-A3B-GGUF",
        "pattern": "UD-Q5_K_XL/*",
        "subdir": "Qwen4-35B-A3B",
        "notes": "Flagship 32 GB GPU quant (~40.2 GiB total; ~28 GiB VRAM + PLE in RAM). Best speed/quality balance on Radeon AI PRO R9700.",
    },
    "qwen4-24gb": {
        "repo": "unsloth/Qwen4-35B-A3B-GGUF",
        "pattern": "UD-IQ4_XS/*",
        "subdir": "Qwen4-35B-A3B",
        "notes": "24 GB GPU quant (~31 GiB total; ~20 GiB VRAM + PLE in RAM). Matches RTX 3090 / RX 7900 XTX.",
    },
    "qwen4-16gb": {
        "repo": "unsloth/Qwen4-35B-A3B-GGUF",
        "pattern": "UD-Q3_K_XL/*",
        "subdir": "Qwen4-35B-A3B",
        "notes": "16 GB GPU quant (use with auto -ncmoe hybrid CPU+GPU offload on cheaper AMD/NVIDIA cards).",
    },
    "qwen4-quality": {
        "repo": "unsloth/Qwen4-35B-A3B-GGUF",
        "pattern": "UD-Q6_K_XL/*",
        "subdir": "Qwen4-35B-A3B",
        "notes": "Higher-precision 6-bit quant for 32 GB+ VRAM + 96 GB RAM hybrid setups.",
    },
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Download GGUF models for llm.asm variants")
    parser.add_argument("--preset", default="qwen4-32gb", choices=sorted(PRESETS.keys()))
    parser.add_argument("--repo", help="Custom Hugging Face repo_id (overrides --preset)")
    parser.add_argument("--pattern", help="Glob pattern inside custom --repo (e.g. 'UD-Q5_K_XL/*')")
    parser.add_argument("--dest", help="Destination directory (default: <repo>/models/<subdir>)")
    parser.add_argument("--list", action="store_true", help="List available presets and exit")
    args = parser.parse_args()

    if args.list:
        for name, cfg in PRESETS.items():
            print(f"{name:14s}  {cfg['repo']} [{cfg['pattern']}]\n{'':16s}{cfg['notes']}")
        return

    try:
        from huggingface_hub import snapshot_download
    except ImportError:
        print(
            "Missing huggingface_hub. Install with:\n"
            "  python -m pip install -U huggingface_hub hf_xet",
            file=sys.stderr,
        )
        raise SystemExit(2)

    if args.repo:
        if is_below_flagship(args.repo) or is_below_flagship(args.pattern or ""):
            raise SystemExit(
                f"Refusing {args.repo}: fetch serves Qwen4 or a larger flagship, not a smaller model."
            )
        repo_id = args.repo
        pattern = args.pattern or "*.gguf"
        subdir = repo_id.split("/")[-1].replace("-GGUF", "")
    else:
        cfg = PRESETS[args.preset]
        repo_id = cfg["repo"]
        pattern = args.pattern or cfg["pattern"]
        subdir = cfg["subdir"]

    dest = Path(args.dest) if args.dest else (MODELS_ROOT / subdir)
    dest.mkdir(parents=True, exist_ok=True)

    print(f"Downloading {repo_id} ({pattern}) -> {dest}", flush=True)
    snapshot_download(
        repo_id=repo_id,
        allow_patterns=[pattern],
        local_dir=str(dest),
    )

    ggufs = sorted(dest.rglob("*.gguf"))
    if not ggufs:
        raise SystemExit(f"No .gguf files found in {dest} matching {pattern}")
    for path in ggufs:
        print(f"  {path.relative_to(dest)}  ({path.stat().st_size / (1024**3):.2f} GiB)", flush=True)
    print("download-complete", flush=True)


if __name__ == "__main__":
    main()
