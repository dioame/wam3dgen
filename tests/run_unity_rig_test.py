"""Check rigged characters in real Unity, without touching your open editor.

    uv run python tests/run_unity_rig_test.py dark_pendukz bisdak_boy
    uv run python tests/run_unity_rig_test.py            # every output/<name> with a _rig.json

Copies unity-playground's Packages/ProjectSettings/scripts plus the given rigged
characters into a temp project, runs Unity in batch mode with tests/unity/RigTest.cs
and prints PASS/FAIL per character (exit code 1 on any failure). Takes a few
minutes because the temp project imports from scratch.
"""

import glob
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAYGROUND = ROOT / "unity-playground"


def find_unity() -> str:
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


def main() -> None:
    names = sys.argv[1:] or sorted(p.parent.name for p in (ROOT / "output").glob("*/*_rig.json"))
    if not names:
        sys.exit("No rigged characters (run wam3dgen-rig first).")
    tmp = Path(tempfile.mkdtemp(prefix="wam3dgen_unitytest_"))
    try:
        for d in ("Packages", "ProjectSettings"):
            shutil.copytree(PLAYGROUND / d, tmp / d)
        for d in ("Editor", "Scripts"):
            shutil.copytree(PLAYGROUND / "Assets" / d, tmp / "Assets" / d)
        shutil.copy2(ROOT / "tests" / "unity" / "RigTest.cs", tmp / "Assets" / "Editor" / "RigTest.cs")
        for n in names:
            src = ROOT / "output" / n
            dst = tmp / "Assets" / "wam3dgen" / n
            dst.mkdir(parents=True)
            for f in (f"{n}.fbx", f"{n}_rig.json"):
                shutil.copy2(src / f, dst / f)
        log = tmp / "unity.log"
        subprocess.run([find_unity(), "-batchmode", "-nographics", "-projectPath", str(tmp),
                        "-executeMethod", "RigTest.Run", "-quit", "-logFile", str(log)])
        report = tmp / "rigtest.txt"
        if not report.is_file():
            print(log.read_text(encoding="utf-8", errors="replace")[-4000:])
            sys.exit("Unity test did not produce a report (see log above).")
        text = report.read_text(encoding="utf-8")
        print(text)
        sys.exit(0 if "ALL PASS" in text else 1)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
