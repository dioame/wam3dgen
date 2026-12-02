"""Run Unity in batch mode on a throwaway copy of the playground.

Used by ``tests/run_unity_rig_test.py`` (real-Unity rig checks) and
``tools/make_unity_screenshots.py`` (README images). Your open Unity editor
is never touched: the playground's Packages / ProjectSettings / scripts and the
chosen characters are copied into a temp folder that is deleted afterwards.
"""

from __future__ import annotations

import glob
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .paths import DEFAULT_OUTPUT, PLAYGROUND

ASSET_SUFFIXES = (".fbx", "_albedo.png", "_normal.png", "_rig.json")


def find_unity() -> str:
    """$WAM3DGEN_UNITY, else the playground's Unity version under Unity Hub, else the newest."""
    env = os.environ.get("WAM3DGEN_UNITY")
    if env and Path(env).is_file():
        return env
    version = ""
    pv = PLAYGROUND / "ProjectSettings" / "ProjectVersion.txt"
    for line in pv.read_text(encoding="utf-8").splitlines():
        if line.startswith("m_EditorVersion:"):
            version = line.split(":", 1)[1].strip()
    exact = Path(rf"C:\Program Files\Unity\Hub\Editor\{version}\Editor\Unity.exe")
    if exact.is_file():
        return str(exact)
    found = sorted(glob.glob(r"C:\Program Files\Unity\Hub\Editor\*\Editor\Unity.exe"))
    if found:
        return found[-1]
    sys.exit("Unity not found. Set WAM3DGEN_UNITY to Unity.exe")


@contextmanager
def temp_project(names: list[str], editor_scripts: list[Path], output: Path = DEFAULT_OUTPUT) -> Iterator[Path]:
    """A disposable Unity project with the playground's setup + ``output/<name>`` characters."""
    tmp = Path(tempfile.mkdtemp(prefix="wam3dgen_unity_"))
    try:
        for d in ("Packages", "ProjectSettings"):
            shutil.copytree(PLAYGROUND / d, tmp / d)
        for d in ("Editor", "Scripts"):
            shutil.copytree(PLAYGROUND / "Assets" / d, tmp / "Assets" / d)
        for script in editor_scripts:
            shutil.copy2(script, tmp / "Assets" / "Editor" / script.name)
        for n in names:
            dst = tmp / "Assets" / "wam3dgen" / n
            dst.mkdir(parents=True)
            for suffix in ASSET_SUFFIXES:
                src = output / n / f"{n}{suffix}"
                if src.is_file():
                    shutil.copy2(src, dst / src.name)
        yield tmp
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def run_method(project: Path, method: str, graphics: bool = False) -> Path:
    """Run a static C# method in batch mode; returns the log path. ``graphics`` is needed to render."""
    log_path = project / "unity.log"
    cmd = [
        find_unity(),
        "-batchmode",
        "-projectPath",
        str(project),
        "-executeMethod",
        method,
        "-quit",
        "-logFile",
        str(log_path),
    ]
    if not graphics:
        cmd.insert(2, "-nographics")
    subprocess.run(cmd)
    return log_path


def log_tail(log: Path, chars: int = 4000) -> str:
    return log.read_text(encoding="utf-8", errors="replace")[-chars:] if log.is_file() else "(no Unity log)"
