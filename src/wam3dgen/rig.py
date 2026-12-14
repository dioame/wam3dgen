"""Auto-rig finished humanoid assets and add Run / Sprint / Walk / Idle / Attack clips.

    uv run wam3dgen-rig dark_pendukz monster3
    uv run wam3dgen-rig dark_pendukz --unity-project unity-playground

Works on output/<name>/<name>.blend (from a normal wam3dgen run) and
overwrites <name>.fbx / <name>.glb with the rigged, animated versions.
Check output/<name>/<name>_anim_preview.png: skeleton fit + animation frames.
Humanoids (two legs, two arms) only; skip props, vehicles and busts.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

from .blender import find_blender, run_script
from .log import log, warn
from .paths import MESH2MOTION_HUMAN, POSE_SCRIPT, RIG_SCRIPT
from .unity_sync import copy_to_unity

MEDIAPIPE = "mediapipe==0.10.14"  # runs in its own env: it pins an old protobuf


def detect_pose(front_png: Path, out_json: Path) -> bool:
    """MediaPipe in an isolated throwaway env (it would downgrade protobuf in ours)."""
    cmd = [
        "uv",
        "run",
        "--no-project",
        "--python",
        "3.11",
        "--with",
        MEDIAPIPE,
        "--with",
        "pillow",
        "python",
        "-I",
        str(POSE_SCRIPT),
        str(front_png),
        str(out_json),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    for line in proc.stdout.splitlines():
        if line.startswith("[wam3dgen"):
            print(line)
    if proc.returncode != 0 or not out_json.is_file():
        log("pose detection unavailable, using shape estimates")
        try:
            print(proc.stderr[-1500:])
        except UnicodeEncodeError:  # cp1252 console can't print uv's box-drawing errors
            print(proc.stderr[-1500:].encode("ascii", "replace").decode())
        return False
    return True


def run_rig(
    blender: str,
    out_dir: Path,
    name: str,
    formats: list[str],
    use_pose: bool = True,
    anim: str = "mesh2motion",
    run_clip: str = "jog",
    cape: bool = False,
) -> dict:
    blend = out_dir / f"{name}.blend"
    if not blend.is_file():
        raise FileNotFoundError(f"{blend} not found; run wam3dgen on the image first")
    work = out_dir / "work" / "rig"
    work.mkdir(parents=True, exist_ok=True)
    for old in work.glob("*.png"):  # frame numbers differ between clip sources
        old.unlink()
    front_png, front_json, kp_json = work / f"{name}_front.png", work / "front.json", work / "keypoints.json"
    # 1. pixel-exact front render  2. 2D pose  3. rig + animate + export
    run_script(
        blender,
        RIG_SCRIPT,
        {
            "mode": "render_front",
            "blend": str(blend),
            "name": name,
            "front_png": str(front_png),
            "front_json": str(front_json),
        },
        work / "job_front.json",
    )
    have_kp = use_pose and detect_pose(front_png, kp_json)
    job = {
        "blend": str(blend),
        "out_dir": str(out_dir),
        "name": name,
        "formats": formats,
        "debug_dir": str(work),
        "front_json": str(front_json),
        "keypoints": str(kp_json) if have_kp else None,
        "anim": anim,
        "m2m_dir": str(MESH2MOTION_HUMAN),
        "run_clip": run_clip,
        "cape": cape,
    }
    run_script(blender, RIG_SCRIPT, job, work / "job_rig.json")
    info = json.loads((out_dir / f"{name}_rig.json").read_text(encoding="utf-8"))
    sheet = contact_sheet([Path(p) for p in info["debug"]], out_dir / f"{name}_anim_preview.png")
    log(f"Rig preview: {sheet}")
    return info


def contact_sheet(shots: list[Path], out: Path, tile: int = 256, cols: int = 6) -> Path:
    shots = [s for s in shots if s.is_file()]
    rows = (len(shots) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tile, rows * (tile + 18)), (30, 32, 36))
    draw = ImageDraw.Draw(sheet)
    for i, s in enumerate(shots):
        im = Image.open(s).convert("RGB").resize((tile, tile), Image.LANCZOS)
        x, y = (i % cols) * tile, (i // cols) * (tile + 18)
        sheet.paste(im, (x, y))
        label = s.stem
        draw.text((x + 4, y + tile + 3), label[-34:], fill=(220, 220, 220))
    sheet.save(out)
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(
        prog="wam3dgen-rig", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("names", nargs="+", help="asset names (folders in output/)")
    ap.add_argument("-o", "--output", default="output")
    ap.add_argument("--formats", default="fbx,glb")
    ap.add_argument("--unity-project", type=Path, help="copy rigged results into <project>/Assets/wam3dgen/<name>/")
    ap.add_argument(
        "--anim",
        choices=["mesh2motion", "procedural"],
        default="mesh2motion",
        help="clip source: Mesh2Motion's CC0 human walk/idle/attack (default) or simple built-in clips",
    )
    ap.add_argument(
        "--run-clip",
        default="jog",
        help="Mesh2Motion clip used for Run (third_party/mesh2motion/human/<name>.glb): jog or sprint",
    )
    ap.add_argument(
        "--cape",
        action="store_true",
        help="add cape bone chains down the back and blend cloth weights onto them (characters with a cape/cloak)",
    )
    ap.add_argument("--no-pose", action="store_true", help="skip MediaPipe; place joints from the mesh shape only")
    ap.add_argument("--blender", help="path to blender.exe")
    args = ap.parse_args(argv)

    blender = find_blender(args.blender)
    formats = [f.strip().lower() for f in args.formats.split(",") if f.strip()]
    failures = 0
    for name in args.names:
        out_dir = Path(args.output).resolve() / name
        print(f"\n=== rig {name}")
        try:
            info = run_rig(
                blender,
                out_dir,
                name,
                formats,
                use_pose=not args.no_pose,
                anim=args.anim,
                run_clip=args.run_clip,
                cape=args.cape,
            )
            if args.unity_project:
                files = [Path(info["files"]["fbx"])] if "fbx" in info["files"] else []
                files += [
                    p
                    for p in (
                        out_dir / f"{name}_albedo.png",
                        out_dir / f"{name}_normal.png",
                        out_dir / f"{name}_rig.json",
                    )
                    if p.is_file()
                ]
                log(f"Copied to Unity: {copy_to_unity(args.unity_project, name, files)}")
            log(f"OK: {out_dir}")
        except Exception as e:  # keep going on batch runs
            failures += 1
            warn(f"FAILED {name}: {e}")
    raise SystemExit(1 if failures else 0)


if __name__ == "__main__":
    main()
