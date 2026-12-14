# AGENTS.md

Instructions for any AI coding agent (Claude Code, Codex, Cursor, Copilot, Gemini CLI, Aider…) working in this repo. Human docs: [README.md](README.md) (pipeline + usage) and [docs/INPUT_GUIDE.md](docs/INPUT_GUIDE.md) (how to make input images).

## What this project is

`wam3dgen` turns one 2D image (usually generated with Gemini) into a Unity-ready 3D asset. It's a Python CLI that runs TripoSR, then drives a headless Blender. The target is Unity import (FBX/GLB, metres, Y-up, origin at the feet).

## Hard constraints

- **Hardware:** RTX 3050 Laptop, **4 GB VRAM**, ~8 GB RAM, Windows 11. Don't propose or switch to models that need more (Hunyuan3D, TRELLIS, InstantMesh…) as local defaults. Keep TripoSR's bake at ≤1024 px; higher resolutions run out of GPU memory.
- **Licences:** everything shipped must be free for commercial use (TripoSR is MIT).
- **Python 3.11 only** (`>=3.11,<3.12`), managed with `uv`. Run things with `uv run …`, never a bare `pip install`.
- **Blender** is 5.3, launched as a subprocess (`blender -b --factory-startup --python <script> -- job.json`, via `wam3dgen.blender.run_script`). Everything under `src/wam3dgen/blender_scripts/` runs *inside* Blender: it may import `bpy`/`bmesh`/`mathutils`, the standard library, numpy (bundled with Blender) and its sibling `wam_bl` package, never `wam3dgen.*` or other host-side packages.
- Docs live as Markdown files in the repo (`README.md`, `docs/`), not in external doc tools.

## Commands

```powershell
uv sync --python 3.11                                          # install (includes the dev group: pytest, ruff)
uv run wam3dgen "input\dark pendukz.jpg" --height 1.8 --preview  # full pipeline, one image
uv run wam3dgen input --height 1.8                             # every image in a folder
uv run wam3dgen-rig dark_pendukz                               # skeleton + Run/Sprint/Walk/Idle/Attack (humanoids only)
uv run wam3dgen-sync                                           # copy output/* into unity-playground/Assets/wam3dgen/
uv run wam3dgen-view                                           # browser viewer on :8765
uv run wam3dgen-showcase dark_pendukz                          # docs/images/<name>_compare.jpg for the README

uv run pytest                                                  # unit tests (seconds; no GPU/Blender/Unity)
uvx ruff check src tests tools && uvx ruff format src tests tools   # lint + format
uv run python tests/run_unity_rig_test.py                      # real-Unity check of rigged chars; needs no open editor
uv run python tools/make_unity_screenshots.py dark_pendukz bisdak_boy  # regenerate README Unity images
```

If a `wam3dgen-*` command is "not found" or `uv sync` says *Access is denied … .exe*, a running command (often
`wam3dgen-view`) locks its launcher: stop it and `uv sync`, or use `uv run python -m wam3dgen.<module>`.

### How to verify a change (in this order; see CONTRIBUTING.md)

1. `uv run pytest` and `uvx ruff check src tests tools`, always.
2. **Generation changes:** run the pipeline on a real input with `--preview` and look at the four
   `output/<name>/<name>_preview_*.png` renders, plus the `[wam3dgen…]` log lines (they include per-stage timings).
3. **Rig / animation changes:** `wam3dgen-rig <name>`, look at `<name>_anim_preview.png`, compare the logged gait
   speeds with the previous run, then `tests/run_unity_rig_test.py`.
4. **Unity importer / playground changes:** `tests/run_unity_rig_test.py` (it compiles the scripts and exercises them).

`input/` and `output/` are git-ignored.

## Pipeline (where to change what)

| # | Stage | File | Notes |
| --- | --- | --- | --- |
| 1 | Sheet split + cut out (dark-bg matte or rembg, mask clean-up, upscale <1200 px, recentre to 85%) | `preprocess.py` `split_turnaround`, `dark_bg_cutout`, `clean_alpha`, `upscale_cutout` (unit-tested), chained by `generate.py` `Generator._cutout_image` | Auto-splits 2-view (`front\|back`) and 3-view (`front\|side\|back`) sheets (`--no-split` disables). Skips rembg on transparent inputs and near-black studio backgrounds where U2Net eats dark anatomy. `--strip-thin` is off by default |
| 2 | TripoSR shape, marching cubes | `generate.py` `Generator.run` | `--mc-resolution`, `--chunk-size` for memory |
| 3 | TripoSR base colour → UV atlas | `third_party/TripoSR/tsr/bake_texture.py` | Blurry; capped at 1024 px |
| 4 | Project sharp source views (front `0°`, optional back `180°`, optional side `±90°`) | `project.py` `project_texture` | Front + back are primary; side fills flanks where `1 - (w_front + w_back)` > 0 |
| 5 | Weld, drop fragments, smooth | `blender_scripts/export_unity.py` `cleanup`, `smooth` | |
| 6 | Decimate + fresh UV unwrap | `blender_scripts/export_unity.py` `decimate`, `unwrap` | Unwraps a relaxed copy, then copies the UVs back |
| 7 | Cycles bake high → low (albedo + tangent normal) | `blender_scripts/export_unity.py` `bake_maps`, `wam_bl/sculpt.py` | Only when decimation happened. GPU (OptiX → CUDA) via `use_gpu_for_cycles`, CPU fallback. `--sculpt`/`--micro` wire Bump layers (albedo-luminance relief + 3D noise grain) into the high material before the bake so they land in the normal map. Previews render in EEVEE (Workbench can't show normal maps), Workbench fallback |
| 8 | Scale, material, export, previews | `blender_scripts/export_unity.py` `normalize`, `make_material`, `export`, `render_preview` | Roughness 1, specular 0 |
| 9 | Batch loop, flags, Unity copy | `cli.py`, `inputs.py`, `unity_sync.copy_to_unity` | `job.json` is the contract between `cli.py` and Blender (keys documented in `docs/ARCHITECTURE.md`) |
| 10 | Rig: front render → MediaPipe 2D joints → skeleton → skin | `rig.py` (orchestrates 3 passes), `blender_scripts/rig_animate.py` entry + `wam_bl/joints.py`, `wam_bl/skeleton.py` (in Blender), `pose_detect.py` (isolated env) | MediaPipe runs via `uv run --no-project --with mediapipe==0.10.14`; never add it to `pyproject.toml` (it downgrades protobuf). Front render is level orthographic, so pixel → world (x, z) is exact (`pixels_to_world`). `--cape` adds `cape_{c}_{s}` chains (`wam_bl/cape.py` `detect_cape_bones`, `cape_weights`, `apply_cape`, `animate_cape`): cloth hanging behind the legs gets its own 5×4 bones parented to the chest, weights bleed on via a vertical+depth ramp (arm bones keep anything not clearly behind the body), and light trailing sway is keyed per clip |
| 11 | Idle / Walk / Attack clips, rigged FBX/GLB, `<name>_rig.json` | `wam_bl/mesh2motion.py` `build_m2m_clips`, `retarget_clip`, `walk_speed_per_height` (default), or `wam_bl/procedural.py` (`--anim procedural`); `wam_bl/rig_export.py` `export` | Default clips are Mesh2Motion's CC0 `jog` (Run) / `sprint` / `walk` / `idle-a` / `sword-attack` from `third_party/mesh2motion/human/` (pinned commit). Retarget rule: arms (`DIRECTION_MATCHED`) copy source bone *directions* (Mesh2Motion rest is a T-pose, ours an A-pose); spine/neck/head/legs copy rotation *from rest* (Mesh2Motion's spine has an S-curve; copying directions hunches our upright characters). Never apply Mesh2Motion actions directly to our bones. Gait speeds (`M2M_SPEEDS`, `foot_speed`) are measured on Mesh2Motion's own skeleton at the planted **toe** (`ball_*`; the ankle lifts early in sprints) and scaled by leg length (thigh height). Measuring on the retargeted body fails for hunched/short-legged characters. Unity's Locomotion blend tree uses `Gait` 0 walk / 1 run / 2 sprint, and the playground interpolates the stored speeds the same way. Procedural rotations go through `Poser.rot` (armature-space Euler, negative X = limb swings forward). Rigged FBX uses `bake_space_transform=False` and turns the armature object 180° for the FBX only (otherwise characters face -Z and walk backwards in Unity). Changing `axis_forward` instead does nothing in Unity. The pivot is moved to the pelvis (ankle depth) so turning spins around the body. Unity's importer sets `bakeAxisConversion` |
| 12 | Unity: Generic rig, clip names/looping, Animator controller, playground motion | `unity-playground/Assets/Editor/Wam3dgenImporter.cs`, `Wam3dgenPlaygroundSetup.cs`, `Assets/Scripts/CharacterPlayground.cs` | `<name>_rig.json` next to the FBX is the "this is rigged" marker; `wam3dgen-sync` copies it. Clip **loop flags also come from it** (`ClipLoops`). New FBXs under `Assets/wam3dgen/` are added to the open scene by `Wam3dgenPlaygroundSetup.SyncCharacters` (after import and on entering Play), so a scene rebuild is never required. Never hard-code which clips loop: a non-looping locomotion clip plays once, freezes and the character "skates". Bump `Wam3dgenImporter.GetVersion()` when import settings change so Unity re-imports existing characters |

## Invariants: don't break these

- **TripoSR camera** (used by `project.py`): it sits at `(1.9·cos az, 1.9·sin az, 0)` in raw mesh coordinates, looks at the origin, Z is up, vertical FOV is 40°, and azimuth 0 is the input view. Image columns increase towards world +Y. This was verified on real data (97% of vertices land inside the silhouette, and the left/right flip was confirmed with the asymmetric gem colours). Any change here must be re-verified the same way.
- `project.py` works in **raw TripoSR coordinates** (`work/<name>_raw.obj`), *before* Blender reorients anything (`--front +x` → Unity +Z).
- UV rows: the GL framebuffer row 0 is the bottom (`v=0`), so arrays are flipped with `[::-1]` to match image rows. The TripoSR texture is saved with `FLIP_TOP_BOTTOM` for the same reason.
- The FBX references textures by file name only (`path_mode="STRIP"`), so textures must sit next to the FBX in `output/<name>/`.
- Images ending in `_back` or `_side` are auxiliary projection views, never assets of their own (`cli.expand_inputs`).
- Lighting is baked into the colours, so the exported material stays matte.

## Shared agent playbook (diagnosing bad outputs)

Always inspect `output/<name>/work/<name>_input.png` alongside the four `<name>_preview_*.png` renders when a result looks off:

- **Multiple mini-statues side by side:** the input was a multi-pose turnaround sheet that didn't trigger `split_turnaround` (e.g. cluttered/gradient background or >3 poses). Crop the front, side and back panels cleanly and pass `--back` / `--side`.
- **Holes through dark necks/thighs or severed black tails:** `rembg` (U2Net) confuses dark anatomy with dark backgrounds, and aggressive hole removal can eat dark shadows. `dark_bg_cutout` handles uniform near-black (`<=22`) studio backgrounds automatically; for mid-dark or noisy backgrounds, pass `--keep-bg-holes` or pre-matte the alpha channel and pass `--no-rembg`.
- **Mottled / diamond-grid blur on shoulders, arms and outer legs:** TripoSR's 1024 px triplane fallback shows up at `±90°` where neither front (`0°`) nor back (`180°`) cameras face the surface. Supply `<name>_side.png` (or `--side PATH`, or a 3-view sheet) so `project.py` row-aligns and paints both flanks (auto-detecting left/right facing direction and ignoring rear-sweeping tails when fitting body spans).
- **Melted thin horns, teeth, spikes or blurry fine detail:** raise marching-cubes detail, reduce Laplacian smoothing, and supersample the CPU/GL projection + Cycles bake while keeping TripoSR's GPU bake capped at 1024 px (safe on 4 GB VRAM):
  ```powershell
  uv run wam3dgen input\monster3.jpg --mc-resolution 320 --smooth 1 --max-faces 30000 --texture-size 4096 --preview
  ```

## Conventions

- Keep the CLI flags, the README flag table and this file in sync when you add or change a stage.
- Repo paths come from `wam3dgen/paths.py`; never re-derive them from `__file__` elsewhere.
- Host-side logging goes through `wam3dgen.log.log` / `warn`; Blender-side through `wam_bl.common.log`. Both use
  the `[wam3dgen…]` prefix, and `wam3dgen.blender.run_script` only echoes lines with that prefix (plus errors).
- New pure logic (image maths, file discovery, parsing) goes in a module unit tests can import without torch,
  Blender or Unity, with a test in `tests/test_*.py`.
- Blender scripts: look shader nodes up by **type**, not by name (names are localised), e.g.
  `next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")`. Wrap slow stages in `Timer` (export) or log durations.
- ruff (lint + format, config in `pyproject.toml`) is the style; CI enforces it.
- Don't commit generated assets, model weights, the user's input images, or assets of unknown licence
  (e.g. the playground's optional `Ground_Stone.jpg` is git-ignored on purpose).

## Known limits / next steps

- Single-view geometry: hair and capes that are thin or flow away from the body come out as blobs. The fix is better input (see INPUT_GUIDE), not code.
- Sides that neither front, back nor side cameras see (under-arms, inner crevices, soles) use TripoSR's colour-matched blur.
- Auto-rig is humanoid/biped only (17 bones, no fingers; tails follow the nearest limb). `--cape` adds `cape_{c}_{s}` chains (5 columns × 4 segments, `wam_bl/cape.py`) that take cloth weights via a vertical+depth ramp and get secondary sway keyed into every clip — use it for capes/cloaks, check `work/rig/<name>_capeweights_*.png`. Verify every rig with `output/<name>/<name>_anim_preview.png`, never just the log.
