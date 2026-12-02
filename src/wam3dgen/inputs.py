"""Input discovery: which files are assets, which are extra views, and asset names."""

from __future__ import annotations

import glob
import re
import sys
from pathlib import Path

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
VIEW_SUFFIXES = ("_back", "_side")  # "<name>_back.png" = extra view of "<name>.png", not an asset


def expand_inputs(items: list[str]) -> list[Path]:
    """Files, folders and globs -> asset images (extra views excluded). Exits if none."""
    out: list[Path] = []
    for item in items:
        p = Path(item)
        if p.is_dir():
            out += sorted(f for f in p.iterdir() if f.suffix.lower() in IMAGE_EXTS)
        elif any(ch in item for ch in "*?["):
            out += sorted(Path(m) for m in glob.glob(item))
        elif p.is_file():
            out.append(p)
        else:
            sys.exit(f"Input not found: {item}")
    out = [f for f in out if not f.stem.lower().endswith(VIEW_SUFFIXES)]
    if not out:
        sys.exit("No input images.")
    return out


def find_view(img: Path, suffix: str) -> Path | None:
    """The ``<stem><suffix>.<ext>`` image next to ``img`` (case-insensitive), if any."""
    target = img.stem.lower() + suffix
    for f in img.parent.iterdir():
        if f.suffix.lower() in IMAGE_EXTS and f.stem.lower() == target:
            return f
    return None


def safe_name(stem: str) -> str:
    """File stem -> asset/folder name: ``"dark pendukz"`` -> ``"dark_pendukz"``."""
    return re.sub(r"[^A-Za-z0-9_]+", "_", stem).strip("_") or "asset"
