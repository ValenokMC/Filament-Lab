# Filament Lab — Project Status

Last updated: 2026-12-11. Also see [`plugin/СОСТОЯНИЕ.md`](../plugin/%D0%A1%D0%9E%D0%A1%D0%A2%D0%9E%D0%AF%D0%9D%D0%98%D0%95.md) and [`CHANGELOG.md`](../CHANGELOG.md).

## Current state

- **Latest commit on `main`:** `aaab03c` (2026-12-07, PR #9: `Filament Lab 2.0: spool stock for any printer, drawn spools, linked tabs`).
- **What is implemented in `main` (v2.0.0 dev):**
  - Core 5 calibration plates + preset bundle integration + nozzle variants (0.2 / 0.6 / 0.8).
  - Spool stock («Склад» tab) for any printer via Orca job journal + Moonraker adapter, drawn style-B spools, ΔE color matching, pre-print plate-weight check, linked calibration ↔ stock tabs, new flask logo.
  - All automated unit tests and dev-server mock UI previews pass in both light/dark themes.
- **Note on stale doc:** `plugin/ПЛАН-СКЛАД.md` still states "code has not been written yet", which is outdated — spool stock code was merged in PR #8 and PR #9 (`2026-12-07`).

## Where work stopped

- **Not yet verified end-to-end in live OrcaSlicer 2.5+:**
  - Full real-Orca walk-through after PR #9 (creating/setting up open spools via «Завести открытые катушки», real Moonraker/Orca event write-offs, plate-weight warning, deleting an active spool with slot fallback).
  - Real-Orca tests on non-Centauri-Carbon printers and clean Orca profiles.
- **Public 2.0.0 release not published yet:** `CHANGELOG.md` remains under `[Unreleased] — 2.0.0`, and `docs/images/` screenshots (`panel.png`, `measurement.png`, `plate-in-orca.png`) are still empty placeholders (`docs/images/README.md`).

## Next steps

1. Perform live verification of Filament Lab 2.0 inside OrcaSlicer 2.5 (stock setup, plate slicing, write-offs, spool archiving).
2. Capture compliant real OrcaSlicer screenshots (no private data/paths) for `docs/images/` and update README placeholders.
3. Prepare and tag public `v2.0.0` release once live verification passes (with owner approval).
4. Backlog features from `plugin/СОСТОЯНИЕ.md`: inventory/rewrite all UI copy, add English UI toggle, two-profile comparison view, Orca 2.5 native calibration mode variants (YOLO / Pass 1 / Pass 2 for Flow), native retraction integration.

## Open questions

- Does OrcaSlicer expose a supported plugin API to trigger built-in *Calibration → Retraction* with preset ranges? (Previous custom 3MF hook experiments were stripped by Orca 2.5 and must not be repeated.)
- Should stale console-era branches (`feature/manual-overrides`, `feature/cosmos-support`) be kept or cleaned up?
