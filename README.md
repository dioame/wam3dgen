# wam3dgen

Turn a single 2D image into a Unity-ready 3D asset.

```
image.png ─► rembg (cut out) ─► TripoSR (AI shape + baked texture) ─► Blender (clean, scale, orient) ─► FBX / GLB ─► Unity Assets/
```

- **AI model:** [TripoSR](https://github.com/VAST-AI-Research/TripoSR) (MIT licence, free for commercial use), runs on a 4 GB GPU.
- **Cleanup/export:** Blender 5.3, headless.
- **Output:** one mesh, one albedo texture, metres, Y-up, facing Unity +Z, origin at the bottom centre.

How to make good input images (angles, lighting, Gemini prompts): **[docs/INPUT_GUIDE.md](docs/INPUT_GUIDE.md)**.

## Setup (already done on this machine)

```powershell
uv sync --python 3.11
```

Requires Blender installed (auto-detected under `C:\Program Files\Blender Foundation\`, or set `WAM3DGEN_BLENDER`).

## Usage

```powershell
uv run wam3dgen input\ranger.png --height 1.8 --preview
uv run wam3dgen input --height 0.3 --unity-project "C:\Unity\MyGame"
uv run wam3dgen --help
```

View results in the browser (orbit/zoom, source image side by side, downloads, "Open in Blender"):

```powershell
uv run wam3dgen-view        # http://127.0.0.1:8765
```

| Flag | Default | Meaning |
| --- | --- | --- |
| `--height` | 1.0 | Real-world height in metres |
| `--max-faces` | 20000 | Decimation target (0 = keep all) |
| `--formats` | fbx,glb | Any of fbx, glb, obj |
| `--unity-project` | – | Copy results to `Assets/wam3dgen/<name>/` |
| `--preview` | off | Render front/3-4/side/back PNGs |
| `--front` | +x | Fix orientation if the model faces the wrong way |
| `--mc-resolution` | 256 | Mesh detail (higher = more VRAM/RAM) |
| `--texture-size` | 1024 | Texture resolution |
| `--chunk-size` | 4096 | Lower if out of GPU memory |
| `--no-rembg` | off | Input already has a transparent background |

Output per asset in `output/<name>/`: `<name>.fbx`, `<name>.glb`, `<name>_albedo.png`, `<name>.blend`, previews, and `work/` (raw mesh, preprocessed input).

## Layout

- `src/wam3dgen/cli.py`: command line, batch loop, Unity copy
- `src/wam3dgen/generate.py`: background removal, TripoSR inference, texture bake
- `src/wam3dgen/blender_unity.py`: runs inside Blender: cleanup, decimate, scale, material, FBX/GLB export, previews
- `third_party/TripoSR/`: upstream TripoSR, patched in `tsr/models/isosurface.py` to use PyMCubes (no CUDA compiler needed)
