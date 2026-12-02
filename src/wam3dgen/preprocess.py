"""Image preprocessing before TripoSR: sheet splitting, background mattes, mask clean-up.

Pure numpy / Pillow / scipy, no GPU or model needed, so it is unit-tested
(``tests/test_preprocess.py``). ``generate.Generator`` chains these together.
"""

from __future__ import annotations

import numpy as np
from PIL import Image

from .log import log


def disk(r: int) -> np.ndarray:
    y, x = np.mgrid[-r : r + 1, -r : r + 1]
    return x * x + y * y <= r * r


def border_bg(rgb: np.ndarray) -> tuple[np.ndarray, float]:
    """Median border colour and fraction of border pixels within 12 levels of it."""
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    bg = np.median(border, axis=0)
    uniform = float(np.mean(np.abs(border - bg).max(-1) < 12))
    return bg, uniform


def split_turnaround(img: Image.Image) -> tuple[Image.Image, Image.Image | None, Image.Image | None]:
    """Detect and split a 2-view (front|back) or 3-view (front|side|back) sheet.

    Returns (front, side, back); returns (img, None, None) for normal single-subject images.
    """
    from scipy.ndimage import binary_dilation, distance_transform_edt, label

    rgba = np.asarray(img.convert("RGBA"))
    H, W = rgba.shape[:2]
    if W < H * 1.35:
        return img, None, None

    has_alpha = rgba[..., 3].min() < 255
    rgb = rgba[..., :3].astype(np.int32)
    bg, uniform = border_bg(rgb)
    if not has_alpha and uniform <= 0.9:
        return img, None, None

    fg = (rgba[..., 3] > 32) if has_alpha else (np.abs(rgb - bg).max(-1) > 10)
    fg_d = binary_dilation(fg, iterations=2)
    lab, n = label(fg_d)
    if n < 2:
        return img, None, None

    sizes = np.bincount(lab.ravel())
    sizes[0] = 0
    major = [i for i in range(1, n + 1) if sizes[i] >= H * W * 0.04]
    if len(major) not in (2, 3):
        return img, None, None
    if sum(sizes[i] for i in major) / max(1, int(fg_d.sum())) < 0.88:
        return img, None, None

    boxes = []
    for i in major:
        ys, xs = np.nonzero(lab == i)
        boxes.append((float(xs.mean()), i, int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())))
    boxes.sort()
    hs = [b[5] - b[4] for b in boxes]
    cys = [(b[4] + b[5]) / 2.0 for b in boxes]
    if min(hs) < H * 0.45 or min(hs) / max(hs) < 0.80 or (max(cys) - min(cys)) > H * 0.10:
        return img, None, None

    # Assign every pixel to its nearest major figure so overlapping tail/hand tips
    # from a neighbouring view are cleanly masked out of each cropped panel.
    dists = np.stack([distance_transform_edt(lab != b[1]) for b in boxes], axis=0)
    owner = np.argmin(dists, axis=0)
    fill = np.array([0, 0, 0, 0] if has_alpha else [*bg.astype(np.uint8), 255], dtype=np.uint8)
    pad = max(8, W // 80)
    panels: list[Image.Image] = []
    for idx, (_, _, x0, x1, _, _) in enumerate(boxes):
        xa, xb = max(0, x0 - pad), min(W, x1 + 1 + pad)
        crop = rgba[:, xa:xb].copy()
        crop[owner[:, xa:xb] != idx] = fill
        panels.append(Image.fromarray(crop if has_alpha else crop[..., :3]))

    if len(panels) == 2:
        log("turnaround sheet: auto-split into front + back views")
        return panels[0], None, panels[1]
    log("turnaround sheet: auto-split into front + side + back views")
    return panels[0], panels[1], panels[2]


def dark_bg_cutout(src: Image.Image, fill_bg_holes: bool) -> Image.Image | None:
    """Direct alpha matte for subjects on a uniform near-black studio background.

    U2Net (rembg) often erases dark necks, inner limbs and black tails when the
    background is also near-black (#000000). When the border is uniformly dark,
    flood-filling from the border preserves 100% of dark interior anatomy while
    removing only genuinely flat background gaps.
    """
    from scipy.ndimage import binary_erosion, label

    src_rgba = np.asarray(src.convert("RGBA"))
    if src_rgba[..., 3].min() < 255:
        return None
    rgb = src_rgba[..., :3].astype(np.int32)
    bg, uniform = border_bg(rgb)
    if uniform <= 0.92 or bg.max() > 22:
        return None

    diff = np.abs(rgb - bg).max(-1)
    bg_cand = diff <= 5
    lab, n = label(bg_cand)
    border_labs = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    true_holes: list[int] = []
    if fill_bg_holes and n > len(border_labs):
        sizes = np.bincount(lab.ravel())
        fg_rough = ~np.isin(lab, list(border_labs))
        fy = np.nonzero(fg_rough)[0]
        y_top, y_span = (int(fy.min()), max(1, int(fy.max() - fy.min()))) if len(fy) else (0, rgb.shape[0])
        for i in range(1, n + 1):
            if i in border_labs or sizes[i] < 120:
                continue
            m = lab == i
            ys = np.nonzero(m)[0]
            core = binary_erosion(m, iterations=2)
            core_px = int(core.sum())
            if core_px < 60:
                continue
            core_flat = float(np.mean(diff[core] <= 2))
            y_rel = (ys.min() - y_top) / y_span
            if core_flat > 0.80 and ((core_px >= 220 and y_rel > 0.30) or y_rel > 0.60):
                true_holes.append(i)

    fg = ~np.isin(lab, list(border_labs) + true_holes)
    flab, fn = label(fg)
    if fn > 1:
        fsizes = np.bincount(flab.ravel())
        fsizes[0] = 0
        fg = (fsizes >= max(50, fsizes.max() * 0.02))[flab]

    edge = fg & ~binary_erosion(fg, iterations=1)
    alpha = fg.astype(np.float32)
    alpha[edge] = np.clip((diff[edge].astype(np.float32) - 2.0) / 18.0, 0.2, 1.0)
    out = np.dstack([src_rgba[..., :3], (alpha * 255.0 + 0.5).astype(np.uint8)])
    log(f"cut-out: dark studio background matte (removed {len(true_holes)} enclosed gap(s))")
    return Image.fromarray(out)


def upscale_cutout(img: Image.Image, target_fg: int = 1200) -> Image.Image:
    """Upscale low-res cutouts up to 2x so thin horns/claws survive projection erosion."""
    from PIL import ImageFilter

    rgba = np.asarray(img.convert("RGBA"))
    ys, xs = np.nonzero(rgba[..., 3] > 16)
    if len(ys) == 0:
        return img
    fg_span = max(int(ys.max() - ys.min()), int(xs.max() - xs.min()))
    if fg_span >= target_fg:
        return img
    scale = min(2.0, target_fg / max(1, fg_span))
    if scale < 1.25:
        return img
    W, H = img.size
    nw, nh = int(round(W * scale)), int(round(H * scale))
    rgb = Image.fromarray(rgba[..., :3]).resize((nw, nh), Image.LANCZOS)
    rgb = rgb.filter(ImageFilter.UnsharpMask(radius=1.1, percent=55, threshold=2))
    a = Image.fromarray(rgba[..., 3]).resize((nw, nh), Image.LANCZOS)
    return Image.merge("RGBA", (*rgb.split(), a))


def clean_alpha(img: Image.Image, src: Image.Image, fill_bg_holes: bool, strip_thin: int) -> Image.Image:
    """Tidy the cut-out mask before TripoSR sees it.

    - strip_thin: morphological opening removes strokes thinner than ~2*px
      (decorative outlines, web/scribble overlays). Off by default because it
      also removes genuinely thin parts (mirror stalks, antennae).
    - fill_bg_holes: rembg keeps background visible through enclosed gaps
      (between a wheel and the body, under an arm). Pixels that match the
      original background colour in sizeable flat patches are made transparent.
    - always: drop loose specks smaller than 2% of the main body.
    """
    from scipy.ndimage import binary_erosion, binary_opening, label

    rgba = np.asarray(img.convert("RGBA")).copy()
    fg = rgba[..., 3] > 127
    H, W = fg.shape
    notes = []

    if strip_thin > 0:
        before = fg.sum()
        fg = binary_opening(fg, structure=disk(strip_thin))
        notes.append(f"stripped thin strokes ({(before - fg.sum()) / max(before, 1) * 100:.1f}% of mask)")

    src_rgba = np.asarray(src.convert("RGBA"))
    has_own_alpha = src_rgba[..., 3].min() < 255
    if fill_bg_holes and not has_own_alpha:
        rgb = src_rgba[..., :3].astype(np.int32)
        bg, uniform = border_bg(rgb)
        if uniform > 0.9:  # only for a plain, uniform background
            diff = np.abs(rgb - bg).max(-1)
            near_bg = fg & (diff < 14)
            lab, n = label(near_bg)
            if n:
                sizes = np.bincount(lab.ravel())
                sizes[0] = 0
                removed = 0
                for i in np.where(sizes >= H * W * 0.0008)[0]:
                    m = lab == i
                    core = binary_erosion(m, iterations=2)
                    # Real background gaps have a flat interior close to `bg`,
                    # whereas shaded highlights/shadows vary across the patch.
                    if core.any() and np.mean(diff[core] <= 6) > 0.70:
                        fg &= ~m
                        removed += 1
                if removed:
                    notes.append(f"removed {removed} background-coloured gap(s)")

    lab, n = label(fg)
    if n > 1:
        sizes = np.bincount(lab.ravel())
        sizes[0] = 0
        keep = sizes >= sizes.max() * 0.02
        dropped = int((sizes > 0).sum() - keep.sum())
        fg = keep[lab]
        if dropped:
            notes.append(f"dropped {dropped} loose speck(s)")

    rgba[..., 3] = np.where(fg, rgba[..., 3], 0)
    if notes:
        log("cut-out: " + ", ".join(notes))
    return Image.fromarray(rgba)
