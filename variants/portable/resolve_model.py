"""Choose and inspect the GGUF shard deploy should serve.

Supports Qwen4-35B-A3B (default all-VRAM flagship) AND stronger/larger open
models (Qwen3.8-Flash-Next 176.9B, GLM-5.3-Flash 320.8B, Nemotron-3.5-Bolt
74B-A9B, Qwen3.5-122B-A10B, Nemotron-3-Super-120B, Qwen3.8-27B, Gemma-4-31B).
Refuses small legacy models (<=14B) unless --allow-small is passed.

Also provides fast binary GGUF header inspection (--inspect) so deploy.ps1 and
deploy.sh configure PLE offload, MTP speculative decoding, and hybrid VRAM+RAM
--fit automatically from real GGUF metadata instead of filename guesses.

Exit codes: 0 path/JSON printed, 2 refused or missing explicit path, 3 nothing found.
"""

from __future__ import annotations

import argparse
import json
import re
import struct
import sys
import tempfile
from pathlib import Path
from typing import Any

# Modern flagship families that are always allowed (even if name contains qwen3/gemma/etc.)
ALLOWED_FLAGSHIP = re.compile(
    r"(qwen4|qwen3\.8|qwen3\.6|qwen3\.5-122b|qwen3\.5-35b|qwen3\.5-27b|"
    r"glm-?5|deepseek-?v4|kimi-?k3|minimax-?m3|"
    r"nemotron-?3\.5-?bolt-?74b|nemotron-?3-?super-?120b|"
    r"gemma-?4-(?:26b|31b)|mistral-?large|llama-?4)",
    re.IGNORECASE,
)

# Small/legacy families refused by default unless matched by ALLOWED_FLAGSHIP or --allow-small
# Exclude MoE active-parameter suffixes like -A3B / -A8B / -A9B via (?<![aA0-9]).
BELOW_FLAGSHIP = re.compile(
    r"(qwen[123](?!\.8|\.6|\.5-(?:122|35|27)b)(?!\d)|"
    r"llama[\-_][123]|gemma-?[123]|phi[\-_]|mistral-?7b|smollm|tinyllama|"
    r"(?:^|[^aA0-9])(?:0\.6|0\.8|1\.5|1\.7|2|3|4|7|8|9|12|14)b(?:[^0-9]|$))",
    re.IGNORECASE,
)

LATER_SHARD = re.compile(r"-0000[2-9]-of-", re.IGNORECASE)
SHARD_NAME = re.compile(r"^(?P<stem>.+)-(?P<idx>\d+)-of-(?P<count>\d+)(?P<ext>\.gguf)$", re.IGNORECASE)
RESERVE_MIB = 8192

QUANT_BY_VRAM = (
    (28000, ("UD-Q5_K_XL", "UD-Q6_K_XL", "UD-IQ4_XS", "UD-Q3_K_XL", "UD-Q2_K_XL")),
    (18000, ("UD-IQ4_XS", "UD-Q3_K_XL", "UD-Q2_K_XL", "UD-Q5_K_XL", "UD-Q6_K_XL")),
    (0, ("UD-Q3_K_XL", "UD-IQ4_XS", "UD-Q2_K_XL", "UD-Q5_K_XL", "UD-Q6_K_XL")),
)

# GGUF scalar type byte sizes
_GGUF_SCALAR_SIZES = {
    0: 1,  # UINT8
    1: 1,  # INT8
    2: 2,  # UINT16
    3: 2,  # INT16
    4: 4,  # UINT32
    5: 4,  # INT32
    6: 4,  # FLOAT32
    7: 1,  # BOOL
    10: 8, # UINT64
    11: 8, # INT64
    12: 8, # FLOAT64
}


def is_qwen4(text: str) -> bool:
    return "qwen4" in (text or "").lower()


def is_below_flagship(text: str) -> bool:
    s = text or ""
    if ALLOWED_FLAGSHIP.search(s):
        return False
    return bool(BELOW_FLAGSHIP.search(s))


def quant_order(vram_mib: int) -> tuple[str, ...]:
    vram = int(vram_mib or 0)
    if vram <= 0:
        return QUANT_BY_VRAM[0][1]
    for floor, order in QUANT_BY_VRAM:
        if vram >= floor:
            return order
    return QUANT_BY_VRAM[-1][1]


def _first_shard(directory: Path) -> Path | None:
    if not directory.is_dir():
        return None
    shards = sorted(directory.glob("*00001-of-*.gguf"))
    if shards:
        return shards[0]
    singles = [
        p for p in sorted(directory.glob("*.gguf"))
        if not LATER_SHARD.search(p.name)
        and not p.name.lower().startswith(("mmproj-", "mtp-", "dflash-", "dspark-", "imatrix"))
    ]
    return singles[0] if singles else None


def _pick_in_tree(base: Path, vram_mib: int) -> Path | None:
    found = _first_shard(base)
    if found and shards_complete(found):
        return found
    for quant in quant_order(vram_mib):
        candidates = [base / quant]
        candidates.extend(p for p in base.glob(f"*/{quant}") if p.is_dir())
        for candidate in candidates:
            found = _first_shard(candidate)
            if found and shards_complete(found):
                return found
    for shard in sorted(base.rglob("*00001-of-*.gguf")):
        if shards_complete(shard):
            return shard
    for single in sorted(base.rglob("*.gguf")):
        if not LATER_SHARD.search(single.name) and not single.name.lower().startswith(("mmproj-", "mtp-", "dflash-", "dspark-", "imatrix")) and shards_complete(single):
            return single
    return None


def shards_complete(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size <= 0:
        return False
    match = SHARD_NAME.match(path.name)
    if match is None:
        return True
    width = len(match.group("idx"))
    count = int(match.group("count"))
    for index in range(1, count + 1):
        sibling = path.with_name(
            f"{match.group('stem')}-{index:0{width}d}-of-{match.group('count')}{match.group('ext')}"
        )
        if not sibling.is_file() or sibling.stat().st_size <= 0:
            return False
    return True


def family_bytes(path: Path) -> int:
    match = SHARD_NAME.match(path.name)
    if match is None:
        return path.stat().st_size
    width = len(match.group("idx"))
    count = int(match.group("count"))
    total = 0
    for index in range(1, count + 1):
        sibling = path.with_name(
            f"{match.group('stem')}-{index:0{width}d}-of-{match.group('count')}{match.group('ext')}"
        )
        if sibling.is_file():
            total += sibling.stat().st_size
    return total or path.stat().st_size


def fits_budget(nbytes: int, vram_mib: int, ram_mib: int) -> bool:
    # Qwen4's file is larger than the GPU because the Engram table stays in RAM.
    # A missing RAM figure must not reject that file.
    if vram_mib <= 0 or ram_mib <= 0:
        return True
    budget = (vram_mib + ram_mib - RESERVE_MIB) * 1024 * 1024
    return nbytes <= max(budget, 0)


def _read_gguf_str(fh) -> str:
    n = struct.unpack("<Q", fh.read(8))[0]
    if n > 16 * 1024 * 1024:
        raise ValueError("oversized GGUF string")
    return fh.read(n).decode("utf-8", errors="replace")


def _skip_gguf_val(fh, vtype: int) -> Any:
    if vtype == 8:  # STRING
        return _read_gguf_str(fh)
    if vtype == 9:  # ARRAY
        elem_type, count = struct.unpack("<IQ", fh.read(12))
        if elem_type in _GGUF_SCALAR_SIZES:
            fh.seek(_GGUF_SCALAR_SIZES[elem_type] * count, 1)
        elif elem_type == 8:
            for _ in range(count):
                n = struct.unpack("<Q", fh.read(8))[0]
                fh.seek(n, 1)
        else:
            for _ in range(count):
                _skip_gguf_val(fh, elem_type)
        return None
    sz = _GGUF_SCALAR_SIZES.get(vtype)
    if sz is None:
        raise ValueError(f"unknown GGUF type {vtype}")
    raw = fh.read(sz)
    if vtype == 4:
        return struct.unpack("<I", raw)[0]
    if vtype == 5:
        return struct.unpack("<i", raw)[0]
    if vtype == 10:
        return struct.unpack("<Q", raw)[0]
    return None


def inspect_gguf(path: Path, vram_mib: int = 0) -> dict[str, Any]:
    """Read GGUF header metadata and tensor names in <5 ms."""
    arch = "unknown"
    has_ple = False
    has_mtp = False
    is_moe = False
    expert_count = 0
    block_count = 0
    n_tensors = 0

    try:
        with open(path, "rb") as fh:
            magic = fh.read(4)
            if magic == b"GGUF":
                ver, n_tensors, n_kv = struct.unpack("<IQQ", fh.read(20))
                for _ in range(min(n_kv, 4096)):
                    key = _read_gguf_str(fh)
                    vtype = struct.unpack("<I", fh.read(4))[0]
                    val = _skip_gguf_val(fh, vtype)
                    if key == "general.architecture" and isinstance(val, str):
                        arch = val
                    elif key.endswith(".expert_count") and isinstance(val, int):
                        expert_count = val
                        if val > 1:
                            is_moe = True
                    elif key.endswith(".block_count") and isinstance(val, int):
                        block_count = val
                    elif "nextn" in key.lower() and isinstance(val, int) and val > 0:
                        has_mtp = True

                # Scan tensor names in shard 1 (and shard 2 if needed) for PLE / MTP / MoE
                for _ in range(min(n_tensors, 4096)):
                    tname = _read_gguf_str(fh)
                    n_dims = struct.unpack("<I", fh.read(4))[0]
                    fh.seek(8 * n_dims + 4 + 8, 1)  # dims + type + offset
                    low = tname.lower()
                    if "per_layer_token_embd" in low:
                        has_ple = True
                    if low.startswith("mtp.") or ".nextn" in low:
                        has_mtp = True
                    if "_exps." in low or "ffn_gate_exps" in low:
                        is_moe = True
    except Exception:
        pass

    # Check last shard as well for MTP / PLE tensors (e.g., Qwen4 puts blk.40/PLE in shard 2)
    match = SHARD_NAME.match(path.name)
    if match is not None and (not has_ple or not has_mtp):
        width = len(match.group("idx"))
        count = int(match.group("count"))
        last_shard = path.with_name(
            f"{match.group('stem')}-{count:0{width}d}-of-{match.group('count')}{match.group('ext')}"
        )
        if last_shard.is_file() and last_shard != path:
            try:
                with open(last_shard, "rb") as fh:
                    if fh.read(4) == b"GGUF":
                        ver, nt2, nkv2 = struct.unpack("<IQQ", fh.read(20))
                        for _ in range(min(nkv2, 4096)):
                            _read_gguf_str(fh)
                            vtype = struct.unpack("<I", fh.read(4))[0]
                            _skip_gguf_val(fh, vtype)
                        for _ in range(min(nt2, 4096)):
                            tname = _read_gguf_str(fh)
                            n_dims = struct.unpack("<I", fh.read(4))[0]
                            fh.seek(8 * n_dims + 4 + 8, 1)
                            low = tname.lower()
                            if "per_layer_token_embd" in low:
                                has_ple = True
                            if low.startswith("mtp.") or ".nextn" in low or (block_count > 0 and low.startswith(f"blk.{block_count}.")):
                                has_mtp = True
                            if "_exps." in low:
                                is_moe = True
            except Exception:
                pass

    if arch == "qwen4exp":
        has_ple = True
        is_moe = True
        # Qwen4-35B-A3B embeds MTP (blk.40); Qwen3.8-Flash-Next ships MTP separately unless detected above
        if "qwen4-35b" in str(path).lower():
            has_mtp = True

    total_b = family_bytes(path)
    total_gib = round(total_b / (1024 ** 3), 2)
    # Estimate active GPU footprint (subtract ~28% for PLE if has_ple)
    est_gpu_gib = total_gib * (0.72 if has_ple else 1.0)
    vram_gib = (vram_mib / 1024.0) if vram_mib > 0 else 32.0
    fits_vram_only = est_gpu_gib <= max(vram_gib - 2.5, 4.0)

    return {
        "path": str(path),
        "arch": arch,
        "has_ple": has_ple,
        "has_mtp": has_mtp,
        "is_moe": is_moe,
        "expert_count": expert_count,
        "block_count": block_count,
        "total_bytes": total_b,
        "total_gib": total_gib,
        "est_gpu_gib": round(est_gpu_gib, 2),
        "fits_vram_only": fits_vram_only,
    }


def _explicit(path: Path, vram_mib: int, allow_small: bool = False) -> Path:
    if path.is_dir():
        found = _pick_in_tree(path, vram_mib)
        if found is None:
            raise SystemExit(f"No GGUF shard in {path}")
        target = found
    elif path.is_file():
        target = path
    else:
        raise SystemExit(f"Model path not found: {path}")
    if LATER_SHARD.search(target.name):
        raise SystemExit(f"Pass the first shard (*00001-of-*), not {target.name}")
    if not shards_complete(target):
        raise SystemExit(f"Refusing {target.name}: shard set is incomplete")
    if not allow_small and is_below_flagship(target.name):
        raise SystemExit(
            f"Refusing {target.name}: deploy serves Qwen4 or a flagship model (pass --allow-small to override)."
        )
    return target


def _auto(models: Path, vram_mib: int) -> Path | None:
    if not models.is_dir():
        return None
    roots = [p for p in sorted(models.iterdir()) if p.is_dir() and is_qwen4(p.name)]
    for root in roots:
        found = _pick_in_tree(root, vram_mib)
        if found and is_qwen4(str(found)):
            return found
    # Fallback to any other allowed flagship folder if Qwen4 isn't present
    for root in sorted(models.iterdir()):
        if root.is_dir() and ALLOWED_FLAGSHIP.search(root.name):
            found = _pick_in_tree(root, vram_mib)
            if found:
                return found
    return None


def _require_fit(path: Path, vram_mib: int, ram_mib: int) -> None:
    if not fits_budget(family_bytes(path), vram_mib, ram_mib):
        gib = family_bytes(path) / (1024 ** 3)
        raise SystemExit(
            f"Refusing {path.name}: {gib:.1f} GiB does not fit in {vram_mib} MiB VRAM + {ram_mib} MiB RAM."
        )


def resolve(root: Path, explicit: str, vram_mib: int, ram_mib: int = 0, allow_small: bool = False) -> Path | None:
    if explicit:
        path = Path(explicit)
        if not path.is_absolute():
            path = root / path
        found = _explicit(path, vram_mib, allow_small=allow_small)
    else:
        found = _auto(root / "models", vram_mib)
    if found is not None:
        _require_fit(found, vram_mib, ram_mib)
    return found


def self_test() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        models = root / "models" / "Qwen4-35B-A3B"
        names = {
            "UD-Q5_K_XL": "Qwen4-35B-A3B-UD-Q5_K_XL-00001-of-00002.gguf",
            "UD-IQ4_XS": "Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf",
            "UD-Q3_K_XL": "Qwen4-35B-A3B-UD-Q3_K_XL-00001-of-00002.gguf",
        }
        for quant, name in names.items():
            folder = models / quant
            folder.mkdir(parents=True)
            (folder / name).write_bytes(b"x")
            (folder / name.replace("00001", "00002")).write_bytes(b"y")

        small = root / "models" / "Qwen3-0.6B-Q8_0.gguf"
        small.write_bytes(b"z")

        assert "UD-Q5_K_XL" in str(resolve(root, "", 32624))
        assert "UD-IQ4_XS" in str(resolve(root, "", 24576))
        assert "UD-Q3_K_XL" in str(resolve(root, "", 16384))

        # Modern stronger/larger flagship models must ALL be accepted
        for flagship_name in (
            "Qwen3.8-Flash-Next-UD-Q2_K_XL-00001-of-00004.gguf",
            "GLM-5.3-Flash-UD-IQ2_XXS-00001-of-00004.gguf",
            "NVIDIA-Nemotron-3.5-Bolt-74B-A9B-UD-Q2_K_XL.gguf",
            "Qwen3.5-122B-A10B-UD-Q2_K_XL.gguf",
            "Qwen3.8-27B-UD-Q6_K_XL.gguf",
            "gemma-4-31B-it-UD-Q5_K_XL.gguf",
        ):
            fp = root / "models" / flagship_name
            fp.parent.mkdir(parents=True, exist_ok=True)
            match = SHARD_NAME.match(fp.name)
            if match is None:
                fp.write_bytes(b"f")
            else:
                width = len(match.group("idx"))
                count = int(match.group("count"))
                for index in range(1, count + 1):
                    fp.with_name(
                        f"{match.group('stem')}-{index:0{width}d}-of-{match.group('count')}{match.group('ext')}"
                    ).write_bytes(b"f")
            assert resolve(root, str(fp), 32624, 98130) == fp, f"Should accept {flagship_name}"

        # Custom MoE active-param (-A3B) inside a path containing '8b' must not false-positive
        custom_moe = root / "tmp_8b" / "Custom-MoE-48B-A3B-UD-Q4_K_XL.gguf"
        custom_moe.parent.mkdir(parents=True, exist_ok=True)
        custom_moe.write_bytes(b"m")
        assert resolve(root, str(custom_moe), 32624, 98130) == custom_moe

        # Legacy small model must be refused by default
        try:
            resolve(root, str(small), 32624, 98130)
            raise AssertionError("Qwen3-0.6B should be refused")
        except SystemExit as exc:
            assert "Refusing" in str(exc)

        # Later shard must be refused
        later = models / "UD-Q5_K_XL" / "Qwen4-35B-A3B-UD-Q5_K_XL-00002-of-00002.gguf"
        try:
            resolve(root, str(later), 32624, 98130)
            raise AssertionError("later shard should be refused")
        except SystemExit as exc:
            assert "00001" in str(exc)

        partial = root / "models" / "Qwen3.8-Flash-Next" / "UD-Q2_K_XL" / "Qwen3.8-Flash-Next-UD-Q2_K_XL-00001-of-00004.gguf"
        partial.parent.mkdir(parents=True)
        partial.write_bytes(b"p")
        try:
            resolve(root, str(partial), 32624, 98130)
            raise AssertionError("incomplete shard set should be refused")
        except SystemExit as exc:
            assert "incomplete" in str(exc)

    assert fits_budget(40 * 1024 ** 3, 32624, 98130)
    assert fits_budget(40 * 1024 ** 3, 32624, 0)
    assert fits_budget(40 * 1024 ** 3, 0, 98130)
    assert fits_budget(87 * 1024 ** 3, 32624, 98130)
    assert fits_budget(101 * 1024 ** 3, 32624, 98130)
    assert not fits_budget(200 * 1024 ** 3, 32624, 98130)
    print("resolve_model self-test ok")


def main() -> None:
    parser = argparse.ArgumentParser(description="Resolve and inspect the flagship GGUF shard for llm.asm deploy")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--model", default="")
    parser.add_argument("--vram-mib", type=int, default=0)
    parser.add_argument("--ram-mib", type=int, default=0)
    parser.add_argument("--allow-small", action="store_true")
    parser.add_argument("--inspect", action="store_true", help="Emit JSON metadata from GGUF header")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    try:
        found = resolve(args.root, args.model, args.vram_mib, args.ram_mib, allow_small=args.allow_small)
    except SystemExit as exc:
        print(exc, file=sys.stderr)
        raise SystemExit(2) from None
    if found is None:
        raise SystemExit(3)
    if args.inspect:
        print(json.dumps(inspect_gguf(found, vram_mib=args.vram_mib)))
    else:
        print(found)


if __name__ == "__main__":
    main()
