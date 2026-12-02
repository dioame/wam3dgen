"""Check rigged characters in real Unity, without touching your open editor.

    uv run python tests/run_unity_rig_test.py dark_pendukz bisdak_boy
    uv run python tests/run_unity_rig_test.py            # every output/<name> with a _rig.json

Runs tests/unity/RigTest.cs in batch mode on a throwaway copy of unity-playground
and prints PASS/FAIL per character (exit code 1 on any failure). Takes a few
minutes because the temp project imports from scratch.
"""

import sys
from pathlib import Path

from wam3dgen.paths import DEFAULT_OUTPUT
from wam3dgen.unity_batch import log_tail, run_method, temp_project

RIG_TEST = Path(__file__).resolve().parent / "unity" / "RigTest.cs"


def main() -> None:
    names = sys.argv[1:] or sorted(p.parent.name for p in DEFAULT_OUTPUT.glob("*/*_rig.json"))
    if not names:
        sys.exit("No rigged characters (run wam3dgen-rig first).")
    with temp_project(names, [RIG_TEST]) as project:
        log = run_method(project, "RigTest.Run")
        report = project / "rigtest.txt"
        if not report.is_file():
            print(log_tail(log))
            sys.exit("Unity test did not produce a report (see log above).")
        text = report.read_text(encoding="utf-8")
    print(text)
    sys.exit(0 if "ALL PASS" in text else 1)


if __name__ == "__main__":
    main()
