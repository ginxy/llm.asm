"""Choose the GGUF shard deploy should serve.

Auto-select stays on Qwen4. The quant follows VRAM, so a 32 GB card does not
pick UD-IQ4_XS just because that name sorts first. An explicit path may be
Qwen4 or a larger flagship. Known smaller families are refused.

Exit codes: 0 path printed, 2 refused or missing explicit path, 3 nothing found.
"""

from __future__ import annotations

import argparse
import re
import sys
import tempfile
from pathlib import Path

# Qwen4 is the floor. "qwen3" must not match "qwen4".
BELOW_FLAGSHIP = re.compile(
    r"(qwen[123](?!\d)|llama[\-_]|gemma|phi[\-_]|mistral|mixtral|smollm|tinyllama|(?:^|[^0-9])(?:0\.6|0\.8|1\.5|1\.7)b)",
    re.IGNORECASE,
)
LATER_SHARD = re.compile(r"-0000[2-9]-of-", re.IGNORECASE)

# Highest floor that the card meets wins. 0 means "VRAM unknown" and is handled
# by quant_order as the 32 GB flagship order.
QUANT_BY_VRAM = (
    (28000, ("UD-Q5_K_XL", "UD-Q6_K_XL", "UD-IQ4_XS", "UD-Q3_K_XL")),
    (18000, ("UD-IQ4_XS", "UD-Q3_K_XL", "UD-Q5_K_XL", "UD-Q6_K_XL")),
    (0, ("UD-Q3_K_XL", "UD-IQ4_XS", "UD-Q5_K_XL", "UD-Q6_K_XL")),
)


def is_qwen4(text: str) -> bool:
    return "qwen4" in (text or "").lower()


def is_below_flagship(text: str) -> bool:
    if is_qwen4(text):
        return False
    return bool(BELOW_FLAGSHIP.search(text or ""))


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
    singles = [p for p in sorted(directory.glob("*.gguf")) if not LATER_SHARD.search(p.name)]
    return singles[0] if singles else None


def _pick_in_tree(base: Path, vram_mib: int) -> Path | None:
    found = _first_shard(base)
    if found:
        return found
    for quant in quant_order(vram_mib):
        candidates = [base / quant]
        candidates.extend(p for p in base.glob(f"*/{quant}") if p.is_dir())
        for candidate in candidates:
            found = _first_shard(candidate)
            if found:
                return found
    for shard in sorted(base.rglob("*00001-of-*.gguf")):
        return shard
    return None


def _explicit(path: Path, vram_mib: int) -> Path:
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
    if is_below_flagship(str(target)):
        raise SystemExit(
            f"Refusing {target.name}: deploy serves Qwen4 or a larger flagship, not a smaller model."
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
    return None


def resolve(root: Path, explicit: str, vram_mib: int) -> Path | None:
    if explicit:
        path = Path(explicit)
        if not path.is_absolute():
            path = root / path
        return _explicit(path, vram_mib)
    return _auto(root / "models", vram_mib)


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

        picked = resolve(root, "", 32624)
        assert picked is not None and "UD-Q5_K_XL" in str(picked), picked
        picked24 = resolve(root, "", 24576)
        assert picked24 is not None and "UD-IQ4_XS" in str(picked24), picked24
        picked16 = resolve(root, "", 16384)
        assert picked16 is not None and "UD-Q3_K_XL" in str(picked16), picked16

        only_small = Path(tmp) / "only-small"
        (only_small / "models").mkdir(parents=True)
        (only_small / "models" / "Qwen3-0.6B.gguf").write_bytes(b"z")
        assert resolve(only_small, "", 32624) is None

        glm = root / "models" / "GLM-5-Q4.gguf"
        glm.write_bytes(b"g")
        assert resolve(root, str(glm), 32624) == glm
        still_qwen = resolve(root, "", 32624)
        assert still_qwen is not None and "UD-Q5_K_XL" in str(still_qwen), still_qwen

        try:
            resolve(root, str(small), 32624)
            raise AssertionError("qwen3 should be refused")
        except SystemExit as exc:
            assert "Refusing" in str(exc)

        later = models / "UD-Q5_K_XL" / "Qwen4-35B-A3B-UD-Q5_K_XL-00002-of-00002.gguf"
        try:
            resolve(root, str(later), 32624)
            raise AssertionError("later shard should be refused")
        except SystemExit as exc:
            assert "00001" in str(exc)

        # Explicit Qwen4 directory still prefers the VRAM quant, not sort order.
        directory = resolve(root, str(models), 32624)
        assert directory is not None and "UD-Q5_K_XL" in str(directory), directory
    print("resolve_model self-test ok")


def main() -> None:
    parser = argparse.ArgumentParser(description="Resolve the flagship GGUF shard for llm.asm deploy")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--model", default="")
    parser.add_argument("--vram-mib", type=int, default=0)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    try:
        found = resolve(args.root, args.model, args.vram_mib)
    except SystemExit as exc:
        print(exc, file=sys.stderr)
        raise SystemExit(2) from None
    if found is None:
        raise SystemExit(3)
    print(found)


if __name__ == "__main__":
    main()
