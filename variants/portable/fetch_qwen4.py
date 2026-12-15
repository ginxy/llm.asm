"""Download Qwen4-35B-A3B (UD-Q5_K_XL) into <repo>/models/Qwen4-35B-A3B.

Backward-compatible wrapper around fetch_model.py with no hardcoded user paths.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_model


def main() -> None:
    if len(sys.argv) == 1:
        sys.argv.extend(["--preset", "qwen4-32gb"])
    fetch_model.main()


if __name__ == "__main__":
    main()
