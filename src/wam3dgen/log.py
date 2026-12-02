"""Console logging with the ``[wam3dgen]`` prefix.

Blender subprocess output is filtered on this prefix (see ``blender.py``), so
anything worth showing the user must go through ``log``.
"""

from __future__ import annotations

import sys


def log(msg: str, tag: str = "") -> None:
    prefix = f"[wam3dgen:{tag}]" if tag else "[wam3dgen]"
    print(f"{prefix} {msg}", flush=True)


def warn(msg: str) -> None:
    print(f"[wam3dgen] {msg}", file=sys.stderr, flush=True)
