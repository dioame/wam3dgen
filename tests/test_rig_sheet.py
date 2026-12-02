from pathlib import Path

from PIL import Image

from wam3dgen.rig import contact_sheet


def test_contact_sheet_grid(tmp_path: Path):
    shots = []
    for i in range(8):
        p = tmp_path / f"shot_{i}.png"
        Image.new("RGB", (64, 64), (i * 30, 0, 0)).save(p)
        shots.append(p)
    out = contact_sheet(shots + [tmp_path / "missing.png"], tmp_path / "sheet.png", tile=32, cols=6)
    im = Image.open(out)
    assert im.size == (6 * 32, 2 * (32 + 18))  # 8 existing shots -> 2 rows; missing file ignored
