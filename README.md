# wam3dgen

Turn a single 2D image into a Unity-ready 3D asset.

- **AI model:** [TripoSR](https://github.com/VAST-AI-Research/TripoSR) (MIT licence, free for commercial use), runs on a 4 GB GPU.
- **Cleanup, bake and export:** Blender 5.3, headless.
- **Output:** one 20k-face mesh, a 2048 px albedo texture and a 2048 px normal map, in metres, Y-up, facing Unity +Z, origin at the bottom centre.

How to make good input images (angles, lighting, Gemini prompts): **[docs/INPUT_GUIDE.md](docs/INPUT_GUIDE.md)**.
Working on this repo with an AI agent (Claude, Codex, Cursor, Copilot, Gemini…)? Read **[AGENTS.md](AGENTS.md)**.

## Pipeline

```
 input/<name>.png ─┐                       (optional) input/<name>_back.png ─┐
                   ▼                                                         │
 1. CUT OUT        rembg removes the background, recentres to 85% of frame   │
                   ▼                                                         │
 2. SHAPE          TripoSR → triplane → marching cubes (~100k faces)         │
                   ▼                                                         │
 3. BASE COLOUR    TripoSR colours baked into a UV atlas (1024 px, blurry)   │
                   ▼                                                         ▼
 4. PROJECT        the sharp source image is painted onto every surface the
                   front camera sees (and the back camera, if a back image
                   is given). TripoSR's colours fill the rest, colour-matched.
                   ▼                                                 (generate.py + project.py)
 ───────────────── Blender, headless ───────────────────────────────────────────────
 5. CLEAN          weld seams, drop floating fragments, Laplacian smooth
 6. LOW-POLY       decimate to 20k faces, fresh UV unwrap (large clean islands)
 7. BAKE           Cycles bakes high-poly → low-poly: albedo + tangent normal map
 8. EXPORT         scale to --height, origin at feet, matte material (roughness 1)
                   → FBX + GLB + .blend + preview renders     (blender_unity.py)
                   ▼
 9. UNITY          optional copy into <project>/Assets/wam3dgen/<name>/
```

Why each step exists:

| Step | Problem it solves |
| --- | --- |
| 4. Project | TripoSR's own colours come from a low-resolution grid, so faces, tattoos and patterns turn to mush. TripoSR always views the input from a fixed camera (azimuth 0, distance 1.9, 40° vertical field of view), so we know exactly where each source pixel lands and can paint it back on at full resolution. |
| 4. Back image | The back is invisible in a single image, so TripoSR guesses it. A matching back view (same character, same pose) gets painted on the same way. It's scaled automatically to the mesh silhouette. |
| 5. Smooth | Marching cubes leaves a lumpy "stair-step" surface. |
| 6. Re-unwrap | TripoSR's UV atlas has thousands of tiny islands, and decimating distorts them. The low-poly mesh gets a fresh layout, unwrapped on a relaxed copy so the islands come out large. |
| 7. Normal map | Keeps the high-poly folds and muscle detail on the 20k-face game mesh. |
| 8. Matte | Light and shadow are already painted into the colours, so any shine looks wet and plastic. |

## Setup

```powershell
uv sync --python 3.11
```

Requires Blender (auto-detected under `C:\Program Files\Blender Foundation\`, or set `WAM3DGEN_BLENDER`, or pass `--blender PATH`). The first run downloads the TripoSR weights (~1.7 GB).

## Usage

```powershell
# One character, 1.8 m tall, with preview renders
uv run wam3dgen "input\dark pendukz.jpg" --height 1.8 --preview

# With an explicit back view
uv run wam3dgen input\ranger.png --back input\ranger_back.png --height 1.8

# Whole folder → straight into a Unity project
uv run wam3dgen input --height 0.3 --unity-project "C:\Unity\MyGame"

uv run wam3dgen --help
```

**Back views are picked up automatically:** put `ranger_back.png` next to `ranger.png`. Files ending in `_back` are never treated as assets of their own. Gemini prompt for a back view: *"The exact same character as the attached image, seen from directly behind, same A-pose, same scale and framing, plain white background, flat even lighting."*

View results in the browser (orbit/zoom, source image side by side, downloads, "Open in Blender"):

```powershell
uv run wam3dgen-view        # http://127.0.0.1:8765
```

| Flag | Default | Meaning |
| --- | --- | --- |
| `--height` | 1.0 | Real-world height in metres |
| `--back` | auto | Back-view image (single input). Default: `<name>_back.*` next to the input |
| `--max-faces` | 20000 | Decimation target (0 = keep all, which also skips the re-bake) |
| `--texture-size` | 2048 | Final albedo / normal map size. TripoSR's own bake is capped at 1024 to fit 4 GB |
| `--smooth` | 2 | Smoothing iterations before decimating (0 = off) |
| `--no-project` | off | Skip step 4 (TripoSR colours only, which are blurry) |
| `--no-rebake` | off | Skip steps 6–7 (keep TripoSR's UVs, no normal map). Faster |
| `--formats` | fbx,glb | Any of fbx, glb, obj |
| `--unity-project` | – | Copy results to `Assets/wam3dgen/<name>/` |
| `--preview` | off | Render front/3-4/side/back PNGs |
| `--front` | +x | Fix orientation if the model faces the wrong way |
| `--mc-resolution` | 256 | Mesh detail (higher = more VRAM/RAM) |
| `--chunk-size` | 4096 | Lower if out of GPU memory |
| `--no-rembg` | off | Input already has a transparent background |

Typical time per asset on an RTX 3050 4 GB: about 2 minutes (TripoSR ~30 s, projection ~5 s, Cycles bake ~1 min on CPU).

## Output

`output/<name>/`:

| File | What |
| --- | --- |
| `<name>.fbx` / `<name>.glb` | Game mesh. The GLB embeds both textures |
| `<name>_albedo.png` | Colour texture (sRGB) |
| `<name>_normal.png` | Tangent-space normal map (OpenGL / Y+, which is what Unity expects) |
| `<name>.blend` | Blender scene with the material set up |
| `<name>_preview_*.png` | Front, three-quarter, side and back renders (with `--preview`) |
| `work/` | Intermediates: `_raw.obj` (TripoSR mesh), `_tripo_albedo.png`, `_albedo.png` (projected, on TripoSR UVs), `_input.png` / `_input_rgba.png` (what TripoSR saw), `job.json` |

**In Unity:** select `<name>_normal.png` → Texture Type **Normal map**. Then, in the material, set Base Map to the albedo, Normal Map to the normal map, and Smoothness to 0.

## Layout

- `src/wam3dgen/cli.py`: command line, batch loop, back-view detection, Unity copy
- `src/wam3dgen/generate.py`: background removal, TripoSR inference, base texture bake, calls the projection
- `src/wam3dgen/project.py`: paints the source image(s) onto the mesh texture (numpy + moderngl, no GPU memory needed)
- `src/wam3dgen/blender_unity.py`: runs inside Blender: cleanup, smoothing, decimation, unwrap, Cycles bake, material, FBX/GLB export, previews
- `src/wam3dgen/viewer.py`: local web viewer
- `third_party/TripoSR/`: upstream TripoSR, patched in `tsr/models/isosurface.py` (uses PyMCubes, so no CUDA compiler is needed) and `tsr/bake_texture.py` (device fix)
