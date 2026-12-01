"""wam3dgen: turn 2D images into Unity-ready 3D assets.

    wam3dgen photo.png
    wam3dgen images/*.png --height 1.8 --unity-project "C:/Unity/MyGame"
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .generate import Generator, GenSettings

BLENDER_SCRIPT = Path(__file__).with_name("blender_unity.py")
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def find_blender(explicit: str | None) -> str:
    candidates = [explicit, os.environ.get("WAM3DGEN_BLENDER"), shutil.which("blender")]
    candidates += sorted(
        glob.glob(r"C:\Program Files\Blender Foundation\Blender *\blender.exe"), reverse=True
    )
    for c in candidates:
        if c and Path(c).is_file():
            return c
    sys.exit("Blender not found. Pass --blender PATH or set WAM3DGEN_BLENDER.")


def expand_inputs(items: list[str]) -> list[Path]:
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
    # "<name>_back.png" / "<name>_side.png" files are auxiliary views, not assets of their own.
    out = [f for f in out if not f.stem.lower().endswith(("_back", "_side"))]
    if not out:
        sys.exit("No input images.")
    return out


def find_view(img: Path, suffix: str) -> Path | None:
    target = img.stem.lower() + suffix
    for f in img.parent.iterdir():
        if f.suffix.lower() in IMAGE_EXTS and f.stem.lower() == target:
            return f
    return None


def safe_name(stem: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]+", "_", stem).strip("_") or "asset"


def run_blender(blender: str, job: dict, job_path: Path) -> dict:
    job_path.write_text(json.dumps(job, indent=2), encoding="utf-8")
    cmd = [blender, "-b", "--factory-startup", "--python-exit-code", "1",
           "--python", str(BLENDER_SCRIPT), "--", str(job_path)]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    for line in proc.stdout.splitlines():
        if line.startswith("[wam3dgen") or "Error" in line or "Traceback" in line:
            print(line)
    if proc.returncode != 0:
        print(proc.stdout[-3000:], proc.stderr[-3000:], sep="\n")
        raise RuntimeError(f"Blender failed (exit {proc.returncode})")
    result = Path(job["out_dir"]) / f"{job['name']}_result.json"
    return json.loads(result.read_text(encoding="utf-8"))


def copy_to_unity(unity_project: Path, name: str, files: list[Path]) -> Path:
    if not (unity_project / "Assets").is_dir():
        sys.exit(f"Not a Unity project (no Assets folder): {unity_project}")
    dest = unity_project / "Assets" / "wam3dgen" / name
    dest.mkdir(parents=True, exist_ok=True)
    for f in files:
        shutil.copy2(f, dest / f.name)
    return dest


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="wam3dgen", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="+", help="image files, folders or globs")
    ap.add_argument("-o", "--output", default="output", help="output folder (default: output)")
    ap.add_argument("--name", help="asset name (single input only; default: file name)")
    ap.add_argument("--height", type=float, default=1.0, help="real-world height in metres (default 1.0)")
    ap.add_argument("--max-faces", type=int, default=20000, help="decimate to this many faces (0 = keep all)")
    ap.add_argument("--formats", default="fbx,glb", help="comma list of fbx,glb,obj (default fbx,glb)")
    ap.add_argument("--front", default="+x", choices=["+x", "-x", "+y", "-y"],
                    help="raw-mesh axis the object's front faces (default +x, TripoSR's camera side)")
    ap.add_argument("--unity-project", type=Path, help="copy results into <project>/Assets/wam3dgen/<name>/")
    ap.add_argument("--no-rembg", action="store_true", help="input already has a transparent/clean background")
    ap.add_argument("--foreground-ratio", type=float, default=0.85)
    ap.add_argument("--mc-resolution", type=int, default=256, help="mesh detail grid (default 256)")
    ap.add_argument("--texture-size", type=int, default=2048, help="final texture px (default 2048)")
    ap.add_argument("--back", type=Path, help="back-view image to paint the back with (single input only; "
                    "otherwise '<name>_back.png' next to the input is used automatically)")
    ap.add_argument("--side", type=Path, help="side-profile image to paint both flanks with (single input only; "
                    "otherwise '<name>_side.png' next to the input or a 3-view turnaround sheet is used)")
    ap.add_argument("--no-split", action="store_true",
                    help="don't auto-split multi-view (front/side/back) turnaround sheets")
    ap.add_argument("--strip-thin", type=int, default=0, metavar="PX",
                    help="remove strokes thinner than ~2*PX px from the cut-out (outline/web overlays; 0 = off)")
    ap.add_argument("--keep-bg-holes", action="store_true",
                    help="don't remove background-coloured gaps inside the cut-out")
    ap.add_argument("--no-project", action="store_true",
                    help="use only TripoSR's blurry colours (skip painting the source image on)")
    ap.add_argument("--smooth", type=int, default=2, help="smoothing iterations before decimation (0 = off)")
    ap.add_argument("--no-rebake", action="store_true",
                    help="keep TripoSR's UVs; skip the clean re-unwrap and albedo/normal-map bake")
    ap.add_argument("--chunk-size", type=int, default=4096, help="lower if you run out of VRAM")
    ap.add_argument("--device", default="auto", help="auto, cuda:0 or cpu")
    ap.add_argument("--preview", action="store_true", help="render front/side/back preview PNGs")
    ap.add_argument("--blender", help="path to blender.exe")
    args = ap.parse_args(argv)

    images = expand_inputs(args.inputs)
    if args.name and len(images) > 1:
        sys.exit("--name only works with a single input image.")
    if args.back and len(images) > 1:
        sys.exit("--back only works with a single input image.")
    if args.back and not args.back.is_file():
        sys.exit(f"Back image not found: {args.back}")
    if args.side and len(images) > 1:
        sys.exit("--side only works with a single input image.")
    if args.side and not args.side.is_file():
        sys.exit(f"Side image not found: {args.side}")
    formats = [f.strip().lower() for f in args.formats.split(",") if f.strip()]
    blender = find_blender(args.blender)
    out_root = Path(args.output).resolve()

    gen = Generator(GenSettings(
        remove_bg=not args.no_rembg, foreground_ratio=args.foreground_ratio,
        mc_resolution=args.mc_resolution, texture_size=args.texture_size,
        chunk_size=args.chunk_size, device=args.device, project=not args.no_project,
        fill_bg_holes=not args.keep_bg_holes, strip_thin=args.strip_thin,
        auto_split=not args.no_split,
    ))

    failures = 0
    for img in images:
        name = safe_name(args.name or img.stem)
        out_dir = out_root / name
        print(f"\n=== {img.name} -> {out_dir}")
        try:
            back = args.back or find_view(img, "_back")
            side = args.side or find_view(img, "_side")
            if back is not None:
                print(f"[wam3dgen] Back view: {back.name}")
            if side is not None:
                print(f"[wam3dgen] Side view: {side.name}")
            obj, tex = gen.run(img, out_dir / "work", name, back_path=back, side_path=side)
            final_tex = out_dir / f"{name}_albedo.png"
            stale_normal = out_dir / f"{name}_normal.png"
            if stale_normal.exists():
                stale_normal.unlink()
            if args.no_rebake:
                # Texture must sit next to the exported models.
                shutil.copy2(tex, final_tex)
            job = {
                "obj": str(obj), "texture": str(final_tex if args.no_rebake else tex),
                "out_dir": str(out_dir), "name": name, "height": args.height,
                "max_faces": args.max_faces, "formats": formats, "preview": args.preview,
                "front_axis": args.front, "smooth": args.smooth, "rebake": not args.no_rebake,
                "texture_size": args.texture_size,
            }
            paths = run_blender(blender, job, out_dir / "work" / "job.json")
            if args.unity_project:
                files = [Path(paths[f]) for f in formats if f in paths] + [final_tex]
                if stale_normal.exists():
                    files.append(stale_normal)
                dest = copy_to_unity(args.unity_project, name, files)
                print(f"[wam3dgen] Copied to Unity: {dest}")
            print(f"[wam3dgen] OK: {out_dir}")
        except Exception as e:  # keep going on batch runs
            failures += 1
            print(f"[wam3dgen] FAILED {img}: {e}", file=sys.stderr)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
