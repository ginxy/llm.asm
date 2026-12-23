"""Portable multi-model GGUF downloader for llm.asm variants (Dec 2026 catalog).

Resolves the repository root relative to this script (no hardcoded paths) and
offers benchmark-backed presets across 4 hardware-fitting tiers for AMD/NVIDIA
GPUs (32 GB VRAM + 96 GB RAM and smaller cards), plus multi-node cluster titans.

Examples:
    python variants/portable/fetch_model.py --list
    python variants/portable/fetch_model.py --preset qwen4-32gb
    python variants/portable/fetch_model.py --preset qwen38-flash-next
    python variants/portable/fetch_model.py --preset nemotron-74b-vram
    python variants/portable/fetch_model.py --preset glm53-flash
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from resolve_model import _first_shard, _pick_in_tree, family_bytes, is_below_flagship, shards_complete

REPO_ROOT = Path(__file__).resolve().parents[2]
MODELS_ROOT = REPO_ROOT / "models"

PRESETS: dict[str, dict[str, str]] = {
    # --- Tier 1: Default All-VRAM Speed King (Qwen4-35B-A3B) ---
    "qwen4-32gb": {
        "tier": "1-vram-flagship",
        "repo": "unsloth/Qwen4-35B-A3B-GGUF",
        "pattern": "UD-Q5_K_XL/*",
        "subdir": "Qwen4-35B-A3B",
        "size_gib": "40.2",
        "notes": "Default 32 GB GPU speed king (56.4B/3B active; ~28 GiB VRAM + PLE in RAM). AA ~25, DeepSWE 61.8. 127-140 tok/s warm MTP on R9700.",
    },
    "qwen4-24gb": {
        "tier": "1-vram-flagship",
        "repo": "unsloth/Qwen4-35B-A3B-GGUF",
        "pattern": "UD-IQ4_XS/*",
        "subdir": "Qwen4-35B-A3B",
        "size_gib": "29.8",
        "notes": "24 GB GPU quant (~20 GiB VRAM + PLE in RAM). Matches RTX 3090 / RX 7900 XTX.",
    },
    "qwen4-16gb": {
        "tier": "1-vram-flagship",
        "repo": "unsloth/Qwen4-35B-A3B-GGUF",
        "pattern": "UD-Q3_K_XL/*",
        "subdir": "Qwen4-35B-A3B",
        "size_gib": "27.8",
        "notes": "16 GB GPU quant (use with auto -fit / -ncmoe hybrid offload on cheaper AMD/NVIDIA cards).",
    },
    "qwen4-quality": {
        "tier": "1-vram-flagship",
        "repo": "unsloth/Qwen4-35B-A3B-GGUF",
        "pattern": "UD-Q6_K_XL/*",
        "subdir": "Qwen4-35B-A3B",
        "size_gib": "46.5",
        "notes": "Higher-precision 6-bit Qwen4-35B-A3B for 32 GB VRAM + 96 GB RAM hybrid setups.",
    },

    # --- Tier 2: STRONGER Than Qwen4-35B-A3B (Hybrid 32 GB VRAM + 96 GB RAM) ---
    "qwen38-flash-next": {
        "tier": "2-stronger-hybrid",
        "repo": "unsloth/Qwen3.8-Flash-Next-GGUF",
        "pattern": "UD-Q2_K_XL/*",
        "subdir": "Qwen3.8-Flash-Next",
        "size_gib": "74.1",
        "notes": "176.9B / 6B active, qwen4exp. AA Intelligence Index v5.0.2 is 28.5 vs Qwen4 24.7. Q2 is 74.1 GiB. Prefer qwen38-flash-next-iq4 on this PC.",
    },
    "qwen38-flash-next-iq4": {
        "tier": "2-stronger-hybrid",
        "repo": "unsloth/Qwen3.8-Flash-Next-GGUF",
        "pattern": "UD-IQ4_XS/*",
        "subdir": "Qwen3.8-Flash-Next",
        "size_gib": "87.2",
        "notes": "Stronger preset for this PC. Same 176.9B model at UD-IQ4_XS (87.2 GiB). AA 28.5 vs Qwen4 24.7. Fits 32 GB VRAM + 96 GB RAM with PLE kept in RAM.",
    },
    "glm53-flash": {
        "tier": "2-stronger-hybrid",
        "repo": "unsloth/GLM-5.3-Flash-GGUF",
        "pattern": "UD-IQ2_XXS/*",
        "subdir": "GLM-5.3-Flash",
        "size_gib": "94.9",
        "notes": "320.8B / 18B active. AA 27.7, above Qwen4 24.7 and below Qwen3.8-Flash-Next 28.5. UD-IQ2_XXS is 94.9 GiB.",
    },
    "glm53-flash-q2xl": {
        "tier": "2-stronger-hybrid",
        "repo": "unsloth/GLM-5.3-Flash-GGUF",
        "pattern": "UD-Q2_K_XL/*",
        "subdir": "GLM-5.3-Flash",
        "size_gib": "101.3",
        "notes": "Higher-precision Q2_K_XL of GLM-5.3-Flash (320.8B/18B active, MIT). Tight hybrid fit in 32G VRAM + 96G RAM.",
    },

    # --- Tier 3: Larger MoE Models Squeezed Into Qwen4's ~27-60 GiB Footprint ---
    "nemotron-74b-vram": {
        "tier": "3-larger-in-vram",
        "repo": "unsloth/NVIDIA-Nemotron-3.5-Bolt-74B-A9B-GGUF",
        "pattern": "NVIDIA-Nemotron-3.5-Bolt-74B-A9B-UD-Q2_K_XL.gguf",
        "subdir": "NVIDIA-Nemotron-3.5-Bolt-74B-A9B",
        "size_gib": "26.8",
        "notes": "74B / 9B active. The 26.8 GiB Q2 file fits inside 32 GB VRAM. AA 21.4, below Qwen4 24.7: a larger model in Qwen4's VRAM budget, not a stronger one.",
    },
    "nemotron-74b-q4": {
        "tier": "3-larger-in-vram",
        "repo": "unsloth/NVIDIA-Nemotron-3.5-Bolt-74B-A9B-GGUF",
        "pattern": "UD-Q4_K_XL/*",
        "subdir": "NVIDIA-Nemotron-3.5-Bolt-74B-A9B",
        "size_gib": "46.8",
        "notes": "74B MoE / 9B active at Q4_K_XL (~32 GiB VRAM + ~15 GiB RAM hybrid).",
    },
    "qwen35-122b-vram": {
        "tier": "3-larger-in-vram",
        "repo": "unsloth/Qwen3.5-122B-A10B-GGUF",
        "pattern": "Qwen3.5-122B-A10B-UD-Q2_K_XL.gguf",
        "subdir": "Qwen3.5-122B-A10B",
        "size_gib": "39.0",
        "notes": "122B MoE / 10B active squeezed into Qwen4's ~40 GiB footprint (single GGUF, hybrid 32G VRAM + ~8G RAM).",
    },
    "qwen35-122b-iq4": {
        "tier": "3-larger-in-vram",
        "repo": "unsloth/Qwen3.5-122B-A10B-GGUF",
        "pattern": "UD-IQ4_NL/*",
        "subdir": "Qwen3.5-122B-A10B",
        "size_gib": "57.2",
        "notes": "122B MoE / 10B active at 4-bit UD-IQ4_NL (hybrid 32G VRAM + ~28G RAM).",
    },
    "nemotron-120b": {
        "tier": "3-larger-in-vram",
        "repo": "unsloth/NVIDIA-Nemotron-3-Super-120B-A12B-GGUF",
        "pattern": "UD-IQ4_XS/*",
        "subdir": "NVIDIA-Nemotron-3-Super-120B-A12B",
        "size_gib": "60.1",
        "notes": "120B MoE / 12B active at 4-bit UD-IQ4_XS (hybrid 32G VRAM + ~30G RAM).",
    },

    # --- Tier 4: 100%-VRAM Dense Alternatives (27B-31B, All Params Active) ---
    "qwen38-27b": {
        "tier": "4-dense-vram",
        "repo": "unsloth/Qwen3.8-27B-GGUF",
        "pattern": "Qwen3.8-27B-UD-Q6_K_XL.gguf",
        "subdir": "Qwen3.8-27B",
        "size_gib": "23.6",
        "notes": "27B Dense Gated DeltaNet at 6-bit (100% VRAM). SWE-bench Pro 61.7, LiveCodeBench 90.3, Terminal-Bench 73.0.",
    },
    "gemma4-31b": {
        "tier": "4-dense-vram",
        "repo": "unsloth/gemma-4-31B-it-GGUF",
        "pattern": "gemma-4-31B-it-UD-Q6_K_XL.gguf",
        "subdir": "gemma-4-31B-it",
        "size_gib": "25.6",
        "notes": "30.7B Dense with thinking mode at 6-bit (100% VRAM). BigBench Extra Hard 74.4%, Tau2 76.9%.",
    },
}

# Multi-node cluster titans (>120 GiB usable on a single 32G+96G PC; require --force or ggml-rpc cluster)
CLUSTER_ONLY: dict[str, dict[str, str]] = {
    "minimax-m3": {
        "repo": "unsloth/MiniMax-M3-GGUF",
        "pattern": "UD-IQ2_XXS/*",
        "subdir": "MiniMax-M3",
        "size_gib": "125.6",
        "notes": "AA Index ~44.4 (frontier multimodal MoE). 125.6 GiB min IQ2 — needs 160 GB+ combined or 2-node ggml-rpc cluster.",
    },
    "deepseek-v41-flash": {
        "repo": "unsloth/DeepSeek-V4.1-Flash-1214-GGUF",
        "pattern": "UD-IQ2_XXS/*",
        "subdir": "DeepSeek-V4.1-Flash-1214",
        "size_gib": "279.8",
        "notes": "AA Index ~32, 552B MoE. 279.8 GiB min IQ2 — needs multi-node ggml-rpc cluster or 384 GB+ RAM.",
    },
    "kimi-k31-pro": {
        "repo": "unsloth/Kimi-K3-GGUF",
        "pattern": "UD-IQ2_XXS/*",
        "subdir": "Kimi-K3",
        "size_gib": "500+",
        "notes": "AA Index ~46.6, 2.8T total / 104B active. Multi-node server cluster only.",
    },
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Download flagship GGUF models for llm.asm variants")
    parser.add_argument("--preset", default="qwen4-32gb", choices=sorted([*PRESETS, *CLUSTER_ONLY]))
    parser.add_argument("--repo", help="Custom Hugging Face repo_id (overrides --preset)")
    parser.add_argument("--pattern", help="Glob pattern inside custom --repo (e.g. 'UD-Q2_K_XL/*')")
    parser.add_argument("--dest", help="Destination directory (default: <repo>/models/<subdir>)")
    parser.add_argument("--force", action="store_true", help="Allow downloading multi-node cluster models (>120 GiB)")
    parser.add_argument("--allow-small", action="store_true", help="Allow smaller legacy models")
    parser.add_argument("--list", action="store_true", help="List available presets and exit")
    parser.add_argument("--locate-preset", default="", help="Print the local first shard for a preset, or exit 3 if it is not downloaded")
    args = parser.parse_args()

    if args.locate_preset:
        cfg = PRESETS.get(args.locate_preset) or CLUSTER_ONLY.get(args.locate_preset)
        if cfg is None:
            raise SystemExit(f"Unknown preset {args.locate_preset}")
        dest = MODELS_ROOT / cfg["subdir"]
        found = None
        if dest.is_dir():
            pat = cfg.get("pattern", "")
            if pat.endswith("/*"):
                qdir = pat[:-2]
                for candidate in [dest / qdir, *(p for p in dest.glob(f"*/{qdir}") if p.is_dir())]:
                    cand = _first_shard(candidate)
                    if cand and shards_complete(cand):
                        found = cand
                        break
            elif pat and "*" not in pat:
                exact = dest / pat
                if exact.is_file():
                    found = exact
                else:
                    matches = sorted(dest.rglob(pat))
                    found = matches[0] if matches else None
            else:
                found = _pick_in_tree(dest, 0)
        if found is None or not shards_complete(found):
            raise SystemExit(3)
        try:
            expected_gib = float(cfg["size_gib"])
        except (KeyError, TypeError, ValueError):
            expected_gib = 0.0
        actual_gib = family_bytes(found) / (1024 ** 3)
        # A shard set that has started writing is not ready. Hugging Face xet
        # publishes the final names before the bytes are all there.
        if expected_gib > 0 and actual_gib < expected_gib * 0.90:
            raise SystemExit(3)
        print(found)
        return

    if args.list:
        print("Fits a single 32 GB VRAM + 96 GB RAM machine (and smaller GPUs via presets):")
        for name, cfg in PRESETS.items():
            print(f"  {name:22s} [{cfg['size_gib']:>5s} GiB]  {cfg['repo']} ({cfg['pattern']})")
            print(f"  {'':22s}             {cfg['notes']}")
        print("\nMulti-node ggml-rpc cluster titans (>120 GiB; pass --force to download):")
        for name, cfg in CLUSTER_ONLY.items():
            print(f"  {name:22s} [{cfg['size_gib']:>5s} GiB]  {cfg['repo']} ({cfg['pattern']})")
            print(f"  {'':22s}             {cfg['notes']}")
        return

    if args.preset in CLUSTER_ONLY and not args.force:
        cfg = CLUSTER_ONLY[args.preset]
        raise SystemExit(
            f"Refusing {args.preset} ({cfg['size_gib']} GiB): exceeds a single 32 GB VRAM + 96 GB RAM box.\n"
            f"{cfg['notes']}\nPass --force if downloading for a multi-node ggml-rpc cluster."
        )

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
        if not args.allow_small and (is_below_flagship(args.repo) or is_below_flagship(args.pattern or "")):
            raise SystemExit(
                f"Refusing {args.repo}: fetch serves Qwen4 or a flagship model (pass --allow-small to override)."
            )
        repo_id = args.repo
        pattern = args.pattern or "*.gguf"
        subdir = repo_id.split("/")[-1].replace("-GGUF", "")
    elif args.preset in CLUSTER_ONLY:
        cfg = CLUSTER_ONLY[args.preset]
        repo_id = cfg["repo"]
        pattern = args.pattern or cfg["pattern"]
        subdir = cfg["subdir"]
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
