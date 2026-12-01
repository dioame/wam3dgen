"""Build a README comparison strip: 2D input next to the 3D preview renders.

    uv run wam3dgen-showcase dark_pendukz click150
    -> docs/images/<name>_compare.jpg   (needs a finished `--preview` run)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
TILE = 420
LABEL_H = 44
GAP = 8
BG = (30, 32, 36)
FG = (230, 230, 230)
VIEWS = (("front", "3D · front"), ("threequarter", "3D · three-quarter"),
         ("side", "3D · side"), ("back", "3D · back"))


def _font(size: int):
    for name in ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _find_input(name: str, inputs: Path) -> Path:
    for f in sorted(inputs.iterdir()):
        stem = "".join(c if c.isalnum() else "_" for c in f.stem).strip("_")
        if f.suffix.lower() in IMAGE_EXTS and stem.lower() == name.lower():
            return f
    sys.exit(f"No input image for '{name}' in {inputs}")


def _fit(img: Image.Image, bg) -> Image.Image:
    img = img.convert("RGBA")
    img.thumbnail((TILE, TILE), Image.LANCZOS)
    tile = Image.new("RGB", (TILE, TILE), bg)
    tile.paste(img, ((TILE - img.width) // 2, (TILE - img.height) // 2), img)
    return tile


def build(name: str, out_root: Path, inputs: Path, dest: Path) -> Path:
    d = out_root / name
    shots = [d / f"{name}_preview_{v}.png" for v, _ in VIEWS]
    missing = [s.name for s in shots if not s.is_file()]
    if missing:
        sys.exit(f"{name}: missing {', '.join(missing)}. Run wam3dgen with --preview first.")
    tiles = [(_fit(Image.open(_find_input(name, inputs)), (255, 255, 255)), "2D input")]
    tiles += [(_fit(Image.open(s), BG), label) for s, (_, label) in zip(shots, VIEWS)]

    W = len(tiles) * TILE + (len(tiles) + 1) * GAP
    H = TILE + LABEL_H + 2 * GAP
    sheet = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(sheet)
    font = _font(20)
    for i, (tile, label) in enumerate(tiles):
        x = GAP + i * (TILE + GAP)
        sheet.paste(tile, (x, GAP))
        tw = draw.textlength(label, font=font)
        draw.text((x + (TILE - tw) / 2, GAP + TILE + 10), label, fill=FG, font=font)
        if i == 0:  # arrow-ish divider between 2D and 3D
            draw.rectangle((x + TILE + 1, GAP, x + TILE + GAP - 2, GAP + TILE), fill=(90, 160, 255))
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f"{name}_compare.jpg"
    sheet.save(out, quality=88, optimize=True)
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="wam3dgen-showcase", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("names", nargs="+", help="asset names (folders in output/)")
    ap.add_argument("-o", "--output", default=str(ROOT / "output"))
    ap.add_argument("-i", "--inputs", default=str(ROOT / "input"))
    ap.add_argument("--dest", default=str(ROOT / "docs" / "images"))
    args = ap.parse_args(argv)
    for n in args.names:
        print(f"[wam3dgen] showcase: {build(n, Path(args.output), Path(args.inputs), Path(args.dest))}")


if __name__ == "__main__":
    main()
