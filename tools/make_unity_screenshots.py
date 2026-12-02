"""Render README screenshots of characters inside the Unity playground.

    uv run python tools/make_unity_screenshots.py dark_pendukz bisdak_boy

Copies unity-playground (packages, settings, scripts) plus the given rigged
characters into a temp project, runs Unity in batch mode WITH graphics
(tools/unity_readme_shots/ReadmeShots.cs builds the real playground scene and
renders through a Unity camera), then composes:

    docs/images/unity_playground.jpg      characters on the playground ground
    docs/images/unity_animations.jpg      Run / Sprint / Attack / Walk frames per character

Only use characters whose source art you own: these images are published.
"""

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from wam3dgen.paths import DOCS_IMAGES
from wam3dgen.unity_batch import log_tail, run_method, temp_project

DEST = DOCS_IMAGES
SHOTS_SCRIPT = Path(__file__).resolve().parent / "unity_readme_shots" / "ReadmeShots.cs"
ROWS = [("run", "Run  (WASD)"), ("sprint", "Sprint  (Shift)"), ("attack", "Attack  (Space)"), ("walk", "Walk  (Ctrl)")]


def font(size):
    for n in ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            pass
    return ImageFont.load_default()


def compose(shots: Path, names: list[str]) -> None:
    DEST.mkdir(parents=True, exist_ok=True)
    hero = Image.open(shots / "hero.png").convert("RGB")
    d = ImageDraw.Draw(hero)
    d.text((24, 20), "Unity playground: generated characters, rigged and animated", fill=(235, 235, 235), font=font(30))
    hero.save(DEST / "unity_playground.jpg", quality=88, optimize=True)

    tile, label_w, gap, head = 260, 210, 6, 44
    rows = [(n, key, label) for n in names for key, label in ROWS if (shots / f"{n}_{key}_0.png").is_file()]
    W = label_w + 4 * (tile + gap) + gap
    H = head + len(rows) * (tile + gap) + gap
    sheet = Image.new("RGB", (W, H), (28, 30, 34))
    d = ImageDraw.Draw(sheet)
    d.text(
        (gap + 6, 10),
        "Mesh2Motion clips retargeted onto generated characters (rendered in Unity)",
        fill=(235, 235, 235),
        font=font(22),
    )
    for r, (n, key, label) in enumerate(rows):
        y = head + r * (tile + gap)
        d.text((gap + 6, y + tile // 2 - 26), n.replace("_", " "), fill=(150, 190, 255), font=font(20))
        d.text((gap + 6, y + tile // 2 + 2), label, fill=(225, 225, 225), font=font(18))
        for i in range(4):
            f = shots / f"{n}_{key}_{i}.png"
            if f.is_file():
                sheet.paste(
                    Image.open(f).convert("RGB").resize((tile, tile), Image.LANCZOS),
                    (label_w + gap + i * (tile + gap), y),
                )
    sheet.save(DEST / "unity_animations.jpg", quality=86, optimize=True)
    print(f"[wam3dgen] wrote {DEST / 'unity_playground.jpg'} and {DEST / 'unity_animations.jpg'}")


def main() -> None:
    names = sys.argv[1:]
    if not names:
        sys.exit("usage: make_unity_screenshots.py <name> [<name> ...]  (rigged output/<name> folders)")
    with temp_project(names, [SHOTS_SCRIPT]) as project:
        log = run_method(project, "ReadmeShots.Run", graphics=True)  # must render: no -nographics
        shots = project / "shots"
        if not (shots / "hero.png").is_file():
            print(log_tail(log))
            sys.exit("Unity did not render the screenshots (see log above).")
        compose(shots, names)


if __name__ == "__main__":
    main()
