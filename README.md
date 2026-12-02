# wam3dgen

Turn a single 2D image into a Unity-ready 3D asset — 100% local and free.

> **Why I built this:** Commercial 3D apps and cloud AI 3D generators are expensive (monthly subscriptions, per-model credits, and paywalled FBX/texture exports). I built `wam3dgen` so anyone with a modest 4 GB laptop GPU can turn concept art into clean, game-ready Unity assets locally for free — with no subscriptions, no credits, and commercial-use-friendly open-source tools.

- **AI model:** [TripoSR](https://github.com/VAST-AI-Research/TripoSR) (MIT licence, free for commercial use), runs on a 4 GB GPU.
- **Cleanup, bake and export:** Blender 5.3, headless.
- **Output:** one 20k-face mesh, a 2048 px albedo texture and a 2048 px normal map, in metres, Y-up, facing Unity +Z, origin at the bottom centre.
- **Testing:** built-in browser viewer (`wam3dgen-view`) and a standalone Unity Playground (`unity-playground/`) wired with Unity MCP.

![2D input vs 3D output: Dark Pendukz](docs/images/dark_pendukz_compare.jpg)

*One Gemini image in, one game-ready model out: 20k faces, 2048 px albedo + normal map, about 2 minutes on a 4 GB laptop GPU. The back is TripoSR's guess; add a back-view image to paint it properly.*

How to make good input images (angles, lighting, Gemini prompts): **[docs/INPUT_GUIDE.md](docs/INPUT_GUIDE.md)**.
Working on this repo with an AI agent (Claude, Codex, Cursor, Copilot, Gemini…)? Read **[AGENTS.md](AGENTS.md)**.

## Pipeline

```
 input/<name>.png ─┐        (optional) _back.png / _side.png or 2–3 view sheet ─┐
                   ▼                                                            │
 1. CUT OUT        auto-splits 2/3-view turnaround sheets; removes background   │
                   (direct matte on dark studio bg, else rembg + gap clean-up), │
                   upscales small crops, recentres to 85% of frame              │
                   ▼                                                            │
 2. SHAPE          TripoSR → triplane → marching cubes (~100k faces)            │
                   ▼                                                            │
 3. BASE COLOUR    TripoSR colours baked into a UV atlas (1024 px, blurry)      │
                   ▼                                                            ▼
 4. PROJECT        the sharp source image is painted onto every surface the
                   front camera sees (plus back 180° and side ±90° flanks when
                   given). TripoSR's colours fill unseen crevices, colour-matched.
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
| 1. Sheet split & mask clean-up | 2-view (`front\|back`) and 3-view (`front\|side\|back`) turnaround sheets on uniform backgrounds are split automatically instead of fusing into multiple statues. On near-black studio backgrounds (`#000000`), direct border flood-fill avoids rembg eating dark necks, limbs and tails; on light backgrounds, enclosed background gaps (between a wheel and body, under an arm) are cleared. Small crops (`<1200 px`) are upscaled so thin horns and claws survive projection. |
| 4. Project | TripoSR's own colours come from a low-resolution grid, so faces, tattoos and patterns turn to mush. TripoSR always views the input from a fixed camera (azimuth 0, distance 1.9, 40° vertical field of view), so we know exactly where each source pixel lands and can paint it back on at full resolution. |
| 4. Back & side views | The back and flanks are invisible in a single front image, so TripoSR guesses them. Matching `<name>_back.*` (`180°`) and `<name>_side.*` (`±90°`, or auto-split from a 3-view sheet) are fitted to the mesh silhouette and painted on cleanly. |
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

Make a README comparison strip (2D input + 4 renders) from a finished `--preview` run, saved to `docs/images/<name>_compare.jpg`:

```powershell
uv run wam3dgen-showcase dark_pendukz
```

View results in the browser (orbit/zoom, source image side by side, downloads, "Open in Blender"):

```powershell
uv run wam3dgen-view        # http://127.0.0.1:8765
```

Test characters in the standalone Unity Playground (`unity-playground/`, pre-wired with `com.coplaydev.unity-mcp` and automatic matte material + normal-map import):

```powershell
uv run wam3dgen-sync        # copy output/* into unity-playground/Assets/wam3dgen/
```

In Unity, open `Assets/Scenes/Playground.unity` (or run **wam3dgen → Rebuild Playground Scene**) and press Play to orbit, spin, switch characters (`A`/`D`), toggle lineup view (`L`), or switch lighting (`T`). To connect Unity MCP, open **Window → MCP for Unity** and start the local server (`http://127.0.0.1:8080/mcp`).

| Flag | Default | Meaning |
| --- | --- | --- |
| `--height` | 1.0 | Real-world height in metres |
| `--back` | auto | Back-view image (single input). Default: `<name>_back.*` next to the input, or right panel of a turnaround sheet |
| `--side` | auto | Side-profile image for `±90°` flanks (single input). Default: `<name>_side.*` next to the input, or middle panel of a 3-view sheet |
| `--no-split` | off | Don't auto-split 2-view (`front\|back`) or 3-view (`front\|side\|back`) turnaround sheets |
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
| `--strip-thin` | 0 | Remove strokes thinner than ~2×PX from the cut-out (decorative outlines, web/scribble overlays). Also removes genuinely thin parts, so use only when needed (2 is a good start) |
| `--keep-bg-holes` | off | Don't remove background-coloured gaps inside the cut-out (use it if a pure-white part of the object goes missing on a white background) |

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
- `src/wam3dgen/showcase.py`: builds the README comparison images in `docs/images/`
- `src/wam3dgen/unity_sync.py`: copies generated assets from `output/` into `unity-playground/Assets/wam3dgen/`
- `unity-playground/`: standalone Unity 6 character-testing playground with `com.coplaydev.unity-mcp`, automatic matte/normal-map import, and an interactive turntable/lineup stage
- `third_party/TripoSR/`: upstream TripoSR, patched in `tsr/models/isosurface.py` (uses PyMCubes, so no CUDA compiler is needed) and `tsr/bake_texture.py` (device fix)

## License

wam3dgen is open source under the [MIT License](LICENSE): use it, change it, ship it in commercial games. Just keep the copyright notice.

Third-party parts keep their own licences, all of which allow commercial use:

| Component | Licence |
| --- | --- |
| [TripoSR](https://github.com/VAST-AI-Research/TripoSR) code + weights (vendored in `third_party/TripoSR/`) | MIT, see [third_party/TripoSR/LICENSE](third_party/TripoSR/LICENSE) |
| [rembg](https://github.com/danielgatis/rembg) / U²-Net model | MIT / Apache-2.0 |
| DINO ViT-B/16 image encoder (downloaded by TripoSR) | Apache-2.0 |
| PyTorch, transformers, trimesh, xatlas, moderngl | BSD / Apache-2.0 / MIT |
| Blender | GPL. Used as an external program, not bundled, so it doesn't affect wam3dgen's licence or your exported models |

Models you generate are yours. The licence of the *input image* still applies, though: only feed in art you made or have the rights to.
