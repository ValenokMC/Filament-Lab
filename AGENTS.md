# Filament Lab (OrcaSlicer Calibration Plugin)

Universal filament calibration and spool-stock plugin tab ("Filament Lab") for OrcaSlicer 2.5+ on Windows (`ValenokMC/Filament-Lab`, MIT). Let users pick a spool, run five core calibration plates (temperature, flow, shrinkage, pressure advance, max volumetric speed) plus retraction guidance, update presets automatically, and track spool stock from Orca/Moonraker print history.

## Language

- Communicate with the owner in Russian, plain words.
- Repository documentation, commit messages, and code identifiers are in English; plugin UI strings and Russian README/design notes are currently in Russian (English UI switch planned). UI copy must follow `plugin/ДИЗАЙН.md` (address user as «вы», name the result on buttons, no promotional filler).

## Owner & context

- **Public repository.** Never commit personal names, printer IPs, user home or local drive paths, Orca account names, or private data — including inside `.3mf`, `.zip`, or screenshots (`docs/images/README.md`).

## Layout

- `plugin/kalibrovka.py` — main plugin entry, profiles, presets, spool stock, actions.
- `plugin/страница.html` — UI page; `plugin/катушка_svg.js` — drawn spool graphics.
- `plugin/модели.py`, `plugin/native_flow.py`, `plugin/native_towers.py` — geometry & 3MF generation.
- `plugin/склад.py` — spool stock & Moonraker/Orca history matching.
- `plugin/шкалы.json` — built-in material calibration scales (PLA, PETG, PETG-CF, PETG-GF, ABS, ASA, PA, TPU).
- `plugin/retraction_gcode.py` — experimental G-code retraction tower post-processor (kept in source, not wired into tab).
- `plugin/build.py` — bundles everything into single-file `dist/kalibrovka.py` (keep `# @@…@@` build markers!).
- `plugin/СОСТОЯНИЕ.md`, `plugin/README.md`, `plugin/ДИЗАЙН.md` — plugin state, code overview, UI guidelines.
- `tests/` — pytest suite (must never touch real OrcaSlicer install or user data).
- `tools/check_public_safety.py`, `tools/build_release.py` — safety scanner & release zip builder.
- `_Локальное/` (git-excluded via `.git/info/exclude`) — local history, dev sandbox server, matrix tests, pre-edit plugin backups.

## Stack & commands

Python 3.9–3.12+ with `trimesh`, `numpy`, `shapely`, `mapbox-earcut`, `DracoPy`, `scipy` (and `pytest` for dev).

```powershell
python -m pytest -q
python tools/check_public_safety.py
python plugin/build.py dist/kalibrovka.py
python tools/build_release.py --version 0.0.0-dev
```

Install into OrcaSlicer: *Plugins → Install local plugin* → `dist/kalibrovka.py` (writes to `%APPDATA%\OrcaSlicer\orca_plugins\kalibrovka.py\kalibrovka.py`; restart Orca after updating).

## Rules

- **Single-file build:** Keep all `# @@…@@` build markers intact in `plugin/`; never edit `dist/kalibrovka.py` directly.
- **Data location:** Store plugin data strictly inside `%APPDATA%\OrcaSlicer\kalibrovka` (files outside Orca's folder trigger user permission prompts).
- **Scales & formulas:** Never alter scales or formulas without a test backed by a real printed caliper measurement; never widen validation bounds just to make a number pass.
- **No printer control / no telemetry:** The tab never sends commands directly to a printer (Orca handles slicing/printing). Zero telemetry.
- **Slicer safety:** Before any real print, verify the full plate path and generated G-code, not just plate loading. Never use the old `slicing_pipeline_plugin` / `plugins` 3MF hooks (Orca 2.5 strips both).
- **Protected `main`:** `main` requires 5 CI checks and squash-merge PRs only. Always run `python -m pytest -q` and `python tools/check_public_safety.py` before opening a PR.
- **Keep backups:** Before major plugin edits locally, save a backup copy in `_Локальное/Резервные копии/`.

## Secrets

- None in repo; live user data stays in `%APPDATA%\OrcaSlicer\kalibrovka` (git-ignored).

## Workflow

- Branch off `main` → small focused PR with tests + `CHANGELOG.md` (`[Unreleased]`) → green CI → squash merge. Never commit `_Локальное/` or `dist/`. No AI authorship lines in commits.

## Status

- Read `docs/STATUS.md` and `plugin/СОСТОЯНИЕ.md` first; update `docs/STATUS.md` at the end of every work session.

## Tool-specific notes

- `.claude/launch.json` defines `"filament-lab-sandbox"` (`python _Локальное/Проверка/dev_server.py --old-backend --stock 8`) for previewing the UI in a browser on mock/sandbox data.
