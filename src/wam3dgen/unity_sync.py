"""Sync generated wam3dgen characters into the Unity Playground project.

uv run wam3dgen-sync
uv run wam3dgen-sync dark_pendukz monster3
uv run wam3dgen-sync --unity-project "C:/Unity/MyGame"
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from .paths import DEFAULT_OUTPUT, PLAYGROUND

DEFAULT_UNITY_PROJECT = PLAYGROUND


def copy_to_unity(unity_project: Path, name: str, files: list[Path]) -> Path:
    """Copy ``files`` into ``<unity_project>/Assets/wam3dgen/<name>/`` and return that folder."""
    if not (unity_project / "Assets").is_dir():
        sys.exit(f"Not a Unity project (no Assets folder): {unity_project}")
    dest = unity_project / "Assets" / "wam3dgen" / name
    dest.mkdir(parents=True, exist_ok=True)
    for f in files:
        shutil.copy2(f, dest / f.name)
    return dest


def find_asset_files(asset_dir: Path) -> list[Path]:
    """Return FBX + albedo + normal (+ rig marker) files for a single output/<name>/ directory."""
    name = asset_dir.name
    candidates = [
        asset_dir / f"{name}.fbx",
        asset_dir / f"{name}_albedo.png",
        asset_dir / f"{name}_normal.png",
        asset_dir / f"{name}_emission.png",
        asset_dir / f"{name}_rig.json",  # marks a rigged character (Idle/Walk/Attack clips)
    ]
    found = [p for p in candidates if p.is_file()]
    if not any(p.suffix.lower() == ".fbx" for p in found):
        # Fallback: pick any .fbx and matching textures in the folder
        fbxs = sorted(asset_dir.glob("*.fbx"))
        if not fbxs:
            return []
        stem = fbxs[0].stem
        found = [fbxs[0]]
        for suffix in ("_albedo.png", "_normal.png", "_emission.png", "_rig.json"):
            tex = asset_dir / f"{stem}{suffix}"
            if tex.is_file():
                found.append(tex)
    return found


def sync_assets(
    output_root: Path,
    unity_project: Path,
    names: list[str] | None = None,
) -> list[str]:
    if not (unity_project / "Assets").is_dir():
        sys.exit(f"Not a Unity project (no Assets folder): {unity_project}")
    if not output_root.is_dir():
        sys.exit(f"Output directory not found: {output_root}")

    if names:
        dirs = [output_root / n for n in names]
    else:
        dirs = sorted(d for d in output_root.iterdir() if d.is_dir() and not d.name.startswith("_"))

    synced: list[str] = []
    for asset_dir in dirs:
        if not asset_dir.is_dir():
            print(f"[wam3dgen-sync] Skipping missing folder: {asset_dir}", file=sys.stderr)
            continue
        files = find_asset_files(asset_dir)
        if not files:
            print(f"[wam3dgen-sync] Skipping {asset_dir.name} (no .fbx found)")
            continue
        dest = copy_to_unity(unity_project, asset_dir.name, files)
        synced.append(asset_dir.name)
        print(f"[wam3dgen-sync] Synced {asset_dir.name} ({len(files)} files) -> {dest}")

    return synced


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="wam3dgen-sync", description=__doc__)
    ap.add_argument("names", nargs="*", help="specific asset folder names under output/ (default: all)")
    ap.add_argument("-o", "--output", type=Path, default=DEFAULT_OUTPUT, help="output folder (default: output)")
    ap.add_argument(
        "--unity-project",
        type=Path,
        default=DEFAULT_UNITY_PROJECT,
        help="target Unity project path (default: unity-playground)",
    )
    args = ap.parse_args(argv)

    synced = sync_assets(args.output, args.unity_project, args.names or None)
    print(f"[wam3dgen-sync] Done: {len(synced)} character(s) synced.")


if __name__ == "__main__":
    main()
