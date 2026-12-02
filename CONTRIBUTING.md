# Contributing to wam3dgen

Thanks for helping! This guide covers dev setup, the workflow, how to verify each kind of change, and recipes for the common tasks. The architecture and file contracts are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). If you use an AI coding agent, it should read [AGENTS.md](AGENTS.md).

## Dev setup

```powershell
git clone https://github.com/dioame/wam3dgen.git
cd wam3dgen
uv sync --python 3.11        # runtime deps + dev group (pytest, ruff)
uv run pytest                # unit tests: should pass in seconds
```

You also need **Blender 5.3** for anything past preprocessing, and **Unity 6 (6000.3)** for the Unity test and screenshots. See the README's [Requirements](README.md#requirements).

## Workflow

1. Branch from `master`.
2. Make the change, keeping it focused.
3. Verify it (next section).
4. `uvx ruff check src tests tools` and `uvx ruff format src tests tools`.
5. Update the docs that describe what you changed: the README flag/command tables, AGENTS.md's pipeline table and invariants, docs/ARCHITECTURE.md contracts, and CHANGELOG.md.
6. Open a pull request saying **what you changed and how you verified it** (paste the relevant log lines or attach the preview image).

CI runs lint, format and unit tests on every push and PR. The heavy checks below can't run in CI (GPU, Blender, Unity), so run them locally and mention them in the PR.

## Verifying changes

| You changed… | Run | Look at |
| --- | --- | --- |
| Anything | `uv run pytest`, `uvx ruff check src tests tools` | All green |
| Preprocessing (`preprocess.py`, `inputs.py`) | Unit tests + `uv run wam3dgen <image> --preview` | `output/<name>/work/<name>_input_rgba.png` (what TripoSR saw) |
| Generation / projection / Blender export | `uv run wam3dgen <image> --height 1.8 --preview` | The 4 `_preview_*.png` renders; log timings vs before |
| Rig / clips / speeds | `uv run wam3dgen-rig <name>` | `<name>_anim_preview.png`; logged gait speeds vs before |
| Unity importer / playground | `uv run python tests/run_unity_rig_test.py` | `ALL PASS` |
| README images | `uv run python tools/make_unity_screenshots.py <names>` | `docs/images/unity_*.jpg` |

**Regression baseline:** before a refactor, run the pipeline and the rig on one character and note the face count, size and gait speeds from the log. They should be identical afterwards; the code is deterministic for the same input.

## Code style

- **ruff** for lint and format (config in `pyproject.toml`, line length 120). CI enforces it.
- Type hints on host-side public functions, plus a docstring that says *why*, not just *what*.
- Repo paths come from `wam3dgen/paths.py`. Logging goes through `wam3dgen.log` (host) or `wam_bl.common.log` (Blender).
- Keep pure logic (image maths, parsing, discovery) importable without torch, Blender or Unity, and unit-test it in `tests/test_*.py`.
- Blender scripts: look nodes up by type, not name. Never import `wam3dgen.*` from `blender_scripts/`.
- Don't commit generated assets, model weights, personal input images, or assets of unknown licence.

## Recipes

### Add a CLI flag to `wam3dgen`

1. Add it to `GenSettings` (`generate.py`) if it affects generation, or to the export `job` dict in `cli.py` if it affects the Blender stage (then read it in `export_unity.py` with a default).
2. Add the `argparse` option in `cli.py`.
3. Document it in the README flag table and, if it adds a `job.json` key, in docs/ARCHITECTURE.md.

### Use a different Mesh2Motion clip

1. Download the clip from Mesh2Motion at the commit in `third_party/mesh2motion/COMMIT` into `third_party/mesh2motion/human/` (see that folder's README). Mesh2Motion assets are CC0.
2. For Run, use `--run-clip <file-stem>`. Otherwise edit the `wanted` list in `wam_bl/mesh2motion.py` `build_m2m_clips`.
3. Locomotion clips must be `loop: True`. The Unity importer reads loop flags from `<name>_rig.json`, so nothing else needs changing.
4. Re-rig, check `_anim_preview.png`, and run `tests/run_unity_rig_test.py`.

### Add a new pipeline stage

1. Put pure logic in its own host module with unit tests.
2. If it needs Blender, add a function to `export_unity.py` (export stage) or a `wam_bl` module (rig stage), wrapped in a `Timer` or logging its duration.
3. Wire it into `cli.py` / `rig.py`, document any new file contract in docs/ARCHITECTURE.md, and add a row to AGENTS.md's pipeline table.

### Release

1. Bump `version` in `pyproject.toml` and `__version__` in `src/wam3dgen/__init__.py`.
2. Move the CHANGELOG "Unreleased" items under the new version.
3. Tag `vX.Y.Z` on `master`.
