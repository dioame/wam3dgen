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

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from run_unity_rig_test import PLAYGROUND, find_unity  # noqa: E402

DEST = ROOT / "docs" / "images"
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
    d.text((gap + 6, 10), "Mesh2Motion clips retargeted onto generated characters (rendered in Unity)",
           fill=(235, 235, 235), font=font(22))
    for r, (n, key, label) in enumerate(rows):
        y = head + r * (tile + gap)
        d.text((gap + 6, y + tile // 2 - 26), n.replace("_", " "), fill=(150, 190, 255), font=font(20))
        d.text((gap + 6, y + tile // 2 + 2), label, fill=(225, 225, 225), font=font(18))
        for i in range(4):
            f = shots / f"{n}_{key}_{i}.png"
            if f.is_file():
                sheet.paste(Image.open(f).convert("RGB").resize((tile, tile), Image.LANCZOS),
                            (label_w + gap + i * (tile + gap), y))
    sheet.save(DEST / "unity_animations.jpg", quality=86, optimize=True)
    print(f"[wam3dgen] wrote {DEST / 'unity_playground.jpg'} and {DEST / 'unity_animations.jpg'}")


def main() -> None:
    names = sys.argv[1:]
    if not names:
        sys.exit("usage: make_unity_screenshots.py <name> [<name> ...]  (rigged output/<name> folders)")
    tmp = Path(tempfile.mkdtemp(prefix="wam3dgen_unityshots_"))
    try:
        for d in ("Packages", "ProjectSettings"):
            shutil.copytree(PLAYGROUND / d, tmp / d)
        for d in ("Editor", "Scripts"):
            shutil.copytree(PLAYGROUND / "Assets" / d, tmp / "Assets" / d)
        shutil.copy2(ROOT / "tools" / "unity_readme_shots" / "ReadmeShots.cs", tmp / "Assets" / "Editor")
        for n in names:
            dst = tmp / "Assets" / "wam3dgen" / n
            dst.mkdir(parents=True)
            for suffix in (".fbx", "_albedo.png", "_normal.png", "_rig.json"):
                src = ROOT / "output" / n / f"{n}{suffix}"
                if src.is_file():
                    shutil.copy2(src, dst / src.name)
        log = tmp / "unity.log"
        subprocess.run([find_unity(), "-batchmode", "-projectPath", str(tmp),
                        "-executeMethod", "ReadmeShots.Run", "-quit", "-logFile", str(log)])
        shots = tmp / "shots"
        if not (shots / "hero.png").is_file():
            print(log.read_text(encoding="utf-8", errors="replace")[-4000:])
            sys.exit("Unity did not render the screenshots (see log above).")
        compose(shots, names)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
