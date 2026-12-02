from pathlib import Path

import pytest

from wam3dgen.unity_sync import copy_to_unity, find_asset_files, sync_assets


def _asset(out: Path, name: str, rig: bool) -> Path:
    d = out / name
    d.mkdir(parents=True)
    for suffix in (".fbx", "_albedo.png", "_normal.png", "_preview_front.png") + (("_rig.json",) if rig else ()):
        (d / f"{name}{suffix}").write_bytes(b"x")
    return d


def test_find_asset_files_includes_rig_marker(tmp_path: Path):
    files = {p.name for p in find_asset_files(_asset(tmp_path, "hero", rig=True))}
    assert files == {"hero.fbx", "hero_albedo.png", "hero_normal.png", "hero_rig.json"}


def test_sync_copies_into_assets_wam3dgen(tmp_path: Path):
    out, proj = tmp_path / "output", tmp_path / "proj"
    (proj / "Assets").mkdir(parents=True)
    _asset(out, "hero", rig=False)
    (out / "_before").mkdir()  # underscore folders are skipped
    assert sync_assets(out, proj) == ["hero"]
    assert (proj / "Assets" / "wam3dgen" / "hero" / "hero.fbx").is_file()


def test_copy_to_unity_rejects_non_project(tmp_path: Path):
    with pytest.raises(SystemExit):
        copy_to_unity(tmp_path, "hero", [])
