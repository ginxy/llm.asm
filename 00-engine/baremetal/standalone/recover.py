"""Read only the diagnostic EFI's M0xxxxxx.LOG files. No model or network needed."""
import argparse
from pathlib import Path
import re

NAME = re.compile(r"M0[0-9A-F]{6}\.LOG", re.I)
HEADER = re.compile(rb"(M0[0-9A-F]{6}):([0-9A-F]{16}):([0-9A-F]{2})\r\n")


def decode(name, raw):
    if not NAME.fullmatch(name) or len(raw) != 131072:
        raise ValueError("Unexpected log name or length")
    result = bytearray()
    stamp = None
    for index in range(256):
        sector = raw[index*512:(index+1)*512]
        header = HEADER.fullmatch(sector[:30])
        if (not header or header[1].decode() != name[:8].upper()
                or (stamp and stamp != header[2]) or int(header[3], 16) != index
                or sector[-2:] != b"\r\n"):
            raise ValueError(f"Unexpected log header at sector {index}")
        stamp = header[2]
        result += sector[30:510]
    return bytes(result).rstrip()


def inspect(path, out):
    if not NAME.fullmatch(path.name) or path.is_symlink() or path.stat().st_size != 131072:
        raise ValueError("Expected a regular 128 KiB M0xxxxxx.LOG")
    text = decode(path.name, path.read_bytes())
    # Keep control sequences and arbitrary console text out of this terminal.
    print(path.name, len(text), "bytes")
    for line in text.decode("ascii", "replace").splitlines():
        if line.startswith(("EFI /", "ExitBootServices", "USB:", "Log /", "USB checkpoint",
                            "Ring-0 selftest", "CPU inference", "AMD IP", "No supported AMD",
                            "VRAM MiB=", "R9700 ", "Compute ", " stage=", "NET:", "M0 ERROR",
                            "ACPI S5", "exception vector=", "selftest FAIL")) or re.fullmatch(r"G[0-9A-F]{8}", line):
            print("  ", re.sub(r"[^ -~]", "?", line[:240]))
    if b"ExitBootServices OK" not in text:
        print("  Only firmware data recovered. The USB driver may not have attached.")
    elif b"ACPI S5 shutdown" not in text:
        print("  No shutdown marker. The last saved checkpoint may precede the actual stop.")
    if out:
        out.mkdir(parents=True, exist_ok=True)
        target = out / (path.stem + ".txt")
        with target.open("xb") as f:
            f.write(text + b"\r\n")
        print("  Saved", target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="USB root directory or a single boot log")
    parser.add_argument("--out", type=Path, help="Save decoded transcripts in this local directory")
    args = parser.parse_args()
    files = ([p for p in args.source.iterdir() if NAME.fullmatch(p.name)]
             if args.source.is_dir() else [args.source])
    if not files:
        raise SystemExit("No M0xxxxxx.LOG files found.")
    errors = False
    for path in sorted(files, key=lambda p: p.stat().st_mtime):
        try:
            inspect(path, args.out)
        except (ValueError, OSError) as exc:
            print(path.name, exc)
            errors = True
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
