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


def _log(msg: str) -> None:
    print(f"[wam3dgen] {msg}", flush=True)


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

    def cutout(self, image_path: Path) -> Image.Image:
        """Background removed and recentred (RGBA, full resolution)."""
        from tsr.utils import remove_background, resize_foreground

        img = Image.open(image_path)
        if self._rembg is not None:
            img = remove_background(img, self._rembg)
            img = resize_foreground(img, self.s.foreground_ratio)
        return img.convert("RGBA")

    def preprocess(self, image_path: Path, debug_out: Path | None = None) -> Image.Image:
        img = self.cutout(image_path)
        arr = np.asarray(img).astype(np.float32) / 255.0
        # TripoSR expects the object composited on 50% gray.
        rgb = arr[:, :, :3] * arr[:, :, 3:4] + (1 - arr[:, :, 3:4]) * 0.5
        out = Image.fromarray((rgb * 255.0).astype(np.uint8))
        if debug_out is not None:
            out.save(debug_out)
            img.save(debug_out.with_name(debug_out.stem + "_rgba.png"))
        self._last_cutout = img
        return out

    def run(self, image_path: Path, out_dir: Path, name: str,
            back_path: Path | None = None) -> tuple[Path, Path]:
        """Returns (obj_path, texture_path) in TripoSR's raw Z-up coordinates."""
        import torch
        import xatlas
        from tsr.bake_texture import bake_texture

        out_dir.mkdir(parents=True, exist_ok=True)
        t = time.time()
        image = self.preprocess(image_path, out_dir / f"{name}_input.png")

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
            back.save(out_dir / f"{name}_back_rgba.png")
        out_tex = out_dir / f"{name}_albedo.png"
        project_texture(obj_path, tex_path, self._last_cutout, back, out_tex,
                        self.s.texture_size, log=lambda m: _log("project: " + m))
        _log(f"Source image projected {self.s.texture_size}px ({time.time() - t:.1f}s)")
        return obj_path, out_tex
