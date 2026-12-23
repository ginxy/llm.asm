"""Read only the diagnostic EFI's M0xxxxxx.LOG files. No model or network needed."""
import argparse
from pathlib import Path
import re
import stat

NAME = re.compile(r"M0[0-9A-F]{6}\.LOG", re.I)
HEADER = re.compile(rb"(M0[0-9A-F]{6}):([0-9A-F]{16}):([0-9A-F]{2})\r\n")


def checked_prefix(name, raw):
    """Stop at the first missing or inconsistent sector. Never join across gaps."""
    if not NAME.fullmatch(name) or len(raw) > 131072:
        raise ValueError("Unexpected log name or length")
    result = bytearray()
    stamp = None
    for index in range(256):
        sector = raw[index*512:(index+1)*512]
        header = HEADER.fullmatch(sector[:30])
        if (len(sector) != 512 or not header or header[1].decode() != name[:8].upper()
                or (stamp and stamp != header[2]) or int(header[3], 16) != index
                or sector[-2:] != b"\r\n"):
            return bytes(result).rstrip(), index
        stamp = header[2]
        result += sector[30:510]
    return bytes(result).rstrip(), None


def decode(name, raw):
    text, bad = checked_prefix(name, raw)
    if bad is not None:
        raise ValueError(f"Missing or inconsistent sector {bad}")
    return text


def inspect(path, out, salvage=False):
    if not NAME.fullmatch(path.name) or not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("Expected a regular M0xxxxxx.LOG")
    with path.open("rb") as src:
        text, bad = checked_prefix(path.name, src.read(131073))
    if bad is not None:
        if not salvage or not text:
            raise ValueError(f"Missing or inconsistent sector {bad}. "
                             + ("Try --salvage for the preceding text." if text else "No readable prefix."))
        print(f"PARTIAL recording. Stopped before sector {bad}.")
    # Keep control sequences and arbitrary console text out of this terminal.
    print(path.name, len(text), "bytes")
    for line in text.decode("ascii", "replace").splitlines():
        if line.startswith(("EFI /", "ExitBootServices", "USB:", "Log /", "USB checkpoint",
                            "Ring-0 selftest", "CPU inference", "AMD IP", "No supported AMD",
                            "VRAM MiB=", "R9700 ", "Compute ", " stage=", "NET:", "M0 ERROR",
                            "Radeon ", "Invalid AMD", "Invalid RCC_", "Full VRAM", "Expected GC",
                            "AMD PCI", "AMD VRAM", "GOP framebuffer", "Experimental R9700",
                            "Log full", "ACPI S5", "exception vector=", "selftest FAIL")) or re.fullmatch(r"G[0-9A-F]{8}", line):
            print("  ", re.sub(r"[^ -~]", "?", line[:240]))
    if len(text) == 256*480:
        print("  Recording at capacity. Later output may be missing.")
    if not any(line.startswith(b"ExitBootServices OK") for line in text.splitlines()):
        print("  Only firmware data recovered. The USB driver may not have attached.")
    elif b"ACPI S5 shutdown" not in text.splitlines():
        print("  No shutdown marker. The last saved checkpoint may precede the actual stop.")
    if out:
        out.mkdir(parents=True, exist_ok=True)
        target = out / (path.stem + (".partial.txt" if bad is not None else ".txt"))
        with target.open("xb") as f:
            f.write(text + b"\r\n")
        print("  Saved", target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="USB root directory or a single boot log")
    parser.add_argument("--out", type=Path, help="Save decoded transcripts in this local directory")
    parser.add_argument("--salvage", action="store_true", help="Keep only complete sectors before the first damaged header")
    args = parser.parse_args()
    files = ([p for p in args.source.iterdir() if NAME.fullmatch(p.name)]
             if args.source.is_dir() else [args.source])
    if not files:
        raise SystemExit("No M0xxxxxx.LOG files found.")
    errors = False
    ordered = []
    for path in files:
        try:
            ordered.append((path.lstat().st_mtime_ns, path))
        except OSError as exc:
            print(path.name, exc)
            errors = True
    for _, path in sorted(ordered):
        try:
            inspect(path, args.out, args.salvage)
        except (ValueError, OSError) as exc:
            print(path.name, exc)
            errors = True
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
