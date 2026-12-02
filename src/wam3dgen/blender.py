"""Find Blender and run our scripts inside it (headless).

Every Blender step is: write a ``job.json``, run
``blender -b --factory-startup --python <script> -- <job.json>``, echo the
``[wam3dgen...]`` lines, and fail loudly with the tail of the output on error.
"""

from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

DEFAULT_GLOB = r"C:\Program Files\Blender Foundation\Blender *\blender.exe"


def find_blender(explicit: str | None = None) -> str:
    """--blender PATH, then $WAM3DGEN_BLENDER, then PATH, then the newest default install."""
    candidates = [explicit, os.environ.get("WAM3DGEN_BLENDER"), shutil.which("blender")]
    candidates += sorted(glob.glob(DEFAULT_GLOB), reverse=True)
    for c in candidates:
        if c and Path(c).is_file():
            return c
    sys.exit("Blender not found. Pass --blender PATH or set WAM3DGEN_BLENDER.")


def _interesting(line: str) -> bool:
    return line.startswith("[wam3dgen") or "Error" in line or "Traceback" in line


def run_script(blender: str, script: Path, job: dict, job_path: Path, env: dict | None = None) -> None:
    """Run a Blender script with ``job`` as its JSON argument. Raises RuntimeError on failure."""
    job_path.parent.mkdir(parents=True, exist_ok=True)
    job_path.write_text(json.dumps(job, indent=2), encoding="utf-8")
    cmd = [blender, "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(script), "--", str(job_path)]
    proc = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env={**os.environ, **(env or {})}
    )
    for line in proc.stdout.splitlines():
        if _interesting(line):
            print(line)
    if proc.returncode != 0:
        print(proc.stdout[-3000:], proc.stderr[-3000:], sep="\n")
        raise RuntimeError(f"Blender step {script.name} failed (exit {proc.returncode})")
