"""Stage 1: image -> textured mesh (OBJ + texture PNG) using TripoSR."""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
TRIPOSR_DIR = ROOT / "third_party" / "TripoSR"
if str(TRIPOSR_DIR) not in sys.path:
    sys.path.insert(0, str(TRIPOSR_DIR))


@dataclass
class GenSettings:
    remove_bg: bool = True
    foreground_ratio: float = 0.85
    mc_resolution: int = 256
    texture_size: int = 2048  # final texture; TripoSR itself bakes at <= 1024
    project: bool = True  # paint the sharp source image over TripoSR's colours
    chunk_size: int = 4096  # lower = less VRAM; 4096 fits a 4 GB GPU
    device: str = "auto"
    fill_bg_holes: bool = True  # drop background-coloured gaps rembg kept (e.g. between wheel and body)
    strip_thin: int = 0  # px: remove strokes thinner than ~2x this (outlines, web/scribble overlays)
    auto_split: bool = True  # split 2-view (front+back) or 3-view (front+side+back) turnaround sheets


def _log(msg: str) -> None:
    print(f"[wam3dgen] {msg}", flush=True)


def _disk(r: int) -> np.ndarray:
    y, x = np.mgrid[-r:r + 1, -r:r + 1]
    return x * x + y * y <= r * r


def _border_bg(rgb: np.ndarray) -> tuple[np.ndarray, float]:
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
    bg, uniform = _border_bg(rgb)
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
        _log("turnaround sheet: auto-split into front + back views")
        return panels[0], None, panels[1]
    _log("turnaround sheet: auto-split into front + side + back views")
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
    bg, uniform = _border_bg(rgb)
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
    _log(f"cut-out: dark studio background matte (removed {len(true_holes)} enclosed gap(s))")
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
    log = []

    if strip_thin > 0:
        before = fg.sum()
        fg = binary_opening(fg, structure=_disk(strip_thin))
        log.append(f"stripped thin strokes ({(before - fg.sum()) / max(before, 1) * 100:.1f}% of mask)")

    src_rgba = np.asarray(src.convert("RGBA"))
    has_own_alpha = src_rgba[..., 3].min() < 255
    if fill_bg_holes and not has_own_alpha:
        rgb = src_rgba[..., :3].astype(np.int32)
        bg, uniform = _border_bg(rgb)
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
                    log.append(f"removed {removed} background-coloured gap(s)")

    lab, n = label(fg)
    if n > 1:
        sizes = np.bincount(lab.ravel())
        sizes[0] = 0
        keep = sizes >= sizes.max() * 0.02
        dropped = int((sizes > 0).sum() - keep.sum())
        fg = keep[lab]
        if dropped:
            log.append(f"dropped {dropped} loose speck(s)")

    rgba[..., 3] = np.where(fg, rgba[..., 3], 0)
    if log:
        _log("cut-out: " + ", ".join(log))
    return Image.fromarray(rgba)


class Generator:
    """Loads TripoSR once and converts any number of images."""

    def __init__(self, settings: GenSettings):
        import torch
        from tsr.system import TSR

        self.s = settings
        if settings.device == "auto":
            self.device = "cuda:0" if torch.cuda.is_available() else "cpu"
        else:
            self.device = settings.device
        if self.device == "cpu":
            _log("WARNING: CUDA not available, running on CPU (slow).")

        t = time.time()
        _log("Loading TripoSR (first run downloads ~1.7 GB)...")
        self.model = TSR.from_pretrained(
            "stabilityai/TripoSR", config_name="config.yaml", weight_name="model.ckpt"
        )
        self.model.renderer.set_chunk_size(settings.chunk_size)
        self.model.to(self.device)
        _log(f"Model ready on {self.device} in {time.time() - t:.1f}s")

        self._rembg = None
        if settings.remove_bg:
            import rembg

            self._rembg = rembg.new_session()

    def _cutout_image(self, src: Image.Image, frame: bool = True) -> Image.Image:
        """Background removed, upscaled if small, and optionally recentred to 85% square."""
        from tsr.utils import remove_background, resize_foreground

        img = src
        if self._rembg is not None:
            dark = dark_bg_cutout(src, self.s.fill_bg_holes)
            if dark is not None:
                img = dark
                if self.s.strip_thin > 0:
                    img = clean_alpha(img, dark, False, self.s.strip_thin)
            else:
                img = remove_background(img, self._rembg)
                img = clean_alpha(img, src, self.s.fill_bg_holes, self.s.strip_thin)
        img = upscale_cutout(img.convert("RGBA"))
        if frame and img.getextrema()[3][0] < 255:
            img = resize_foreground(img, self.s.foreground_ratio)
        return img.convert("RGBA")

    def cutout(self, image_path: Path) -> Image.Image:
        """Background removed and recentred (RGBA, full resolution)."""
        return self._cutout_image(Image.open(image_path), frame=True)

    def preprocess_image(self, src: Image.Image, debug_out: Path | None = None) -> Image.Image:
        img = self._cutout_image(src, frame=True)
        arr = np.asarray(img).astype(np.float32) / 255.0
        # TripoSR expects the object composited on 50% gray.
        rgb = arr[:, :, :3] * arr[:, :, 3:4] + (1 - arr[:, :, 3:4]) * 0.5
        out = Image.fromarray((rgb * 255.0).astype(np.uint8))
        if debug_out is not None:
            out.save(debug_out)
            img.save(debug_out.with_name(debug_out.stem + "_rgba.png"))
        self._last_cutout = img
        return out

    def preprocess(self, image_path: Path, debug_out: Path | None = None) -> Image.Image:
        return self.preprocess_image(Image.open(image_path), debug_out)

    def run(self, image_path: Path, out_dir: Path, name: str,
            back_path: Path | None = None,
            side_path: Path | None = None) -> tuple[Path, Path]:
        """Returns (obj_path, texture_path) in TripoSR's raw Z-up coordinates."""
        import torch
        import xatlas
        from tsr.bake_texture import bake_texture

        out_dir.mkdir(parents=True, exist_ok=True)
        src = Image.open(image_path)
        front_src, sheet_side, sheet_back = (
            split_turnaround(src) if self.s.auto_split else (src, None, None)
        )

        t = time.time()
        image = self.preprocess_image(front_src, out_dir / f"{name}_input.png")

        with torch.no_grad():
            scene_codes = self.model([image], device=self.device)
        _log(f"Inference {time.time() - t:.1f}s")

        t = time.time()
        meshes = self.model.extract_mesh(
            scene_codes, has_vertex_color=False, resolution=self.s.mc_resolution
        )
        mesh = meshes[0]
        _log(f"Mesh extracted: {len(mesh.vertices)} verts, {len(mesh.faces)} faces ({time.time() - t:.1f}s)")

        t = time.time()
        bake_res = min(self.s.texture_size, 1024)  # higher OOMs a 4 GB GPU, and adds nothing
        bake = bake_texture(mesh, self.model, scene_codes[0], bake_res)
        obj_path = out_dir / f"{name}_raw.obj"
        tex_path = out_dir / f"{name}_tripo_albedo.png"
        xatlas.export(
            str(obj_path),
            mesh.vertices[bake["vmapping"]],
            bake["indices"],
            bake["uvs"],
            mesh.vertex_normals[bake["vmapping"]],
        )
        Image.fromarray((bake["colors"] * 255.0).astype(np.uint8)).transpose(
            Image.FLIP_TOP_BOTTOM
        ).save(tex_path)
        _log(f"TripoSR texture baked {bake_res}px ({time.time() - t:.1f}s)")

        if torch.cuda.is_available():
            torch.cuda.empty_cache()

        if not self.s.project:
            return obj_path, tex_path
        from .project import project_texture

        t = time.time()
        back = None
        if back_path is not None:
            back = self.cutout(back_path)
        elif sheet_back is not None:
            back = self._cutout_image(sheet_back, frame=True)
        if back is not None:
            back.save(out_dir / f"{name}_back_rgba.png")

        side = None
        if side_path is not None:
            side = self._cutout_image(Image.open(side_path), frame=False)
        elif sheet_side is not None:
            side = self._cutout_image(sheet_side, frame=False)
        if side is not None:
            side.save(out_dir / f"{name}_side_rgba.png")

        out_tex = out_dir / f"{name}_albedo.png"
        project_texture(obj_path, tex_path, self._last_cutout, back, out_tex,
                        self.s.texture_size, side=side, log=lambda m: _log("project: " + m))
        _log(f"Source image projected {self.s.texture_size}px ({time.time() - t:.1f}s)")
        return obj_path, out_tex
