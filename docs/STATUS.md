# Filament Lab — Project Status

Last updated: 2026-12-28. Also see [`plugin/СОСТОЯНИЕ.md`](../plugin/%D0%A1%D0%9E%D0%A1%D0%A2%D0%9E%D0%AF%D0%9D%D0%98%D0%95.md) and [`CHANGELOG.md`](../CHANGELOG.md).

## Stock colour clipboard (2026-12-28)

- The spool HEX button and successful first-slot preset selection now copy the displayed colour through Win32. Browser clipboard methods remain available if native copying fails.
- 266 tests passed, including simulated Win32 failures and 64-bit handles. The tests leave the system clipboard untouched. The message-only owner window was separately checked on Windows.
- **Installed & verified live (2026-12-28):** `dist/kalibrovka.py` replaced the installed OrcaSlicer plugin entry (SHA-256 verified), and owner confirmed the updated UI, HEX clipboard copy and stock workflow work in live OrcaSlicer.

## UI Canon acceptance (2026-12-28)

- [Design passport](../DESIGN.md) records the two-tab layout, shared theme tokens and the menu-path exception. Both tabs use the same spacing, radii, text sizes and contrast roles.
- Static Canon check passed with only the two documented menu arrows. All 16 sandbox renders passed at 375, 768, 1280 and 1920 px in both themes. Keyboard focus, reduced motion, scaled layout, grouped and empty stock, active editing and calibration steps were also checked in Chromium.
- The previous UI Canon build was installed and tested in OrcaSlicer. Browser-only clipboard copying failed in its WebView. Performance was not profiled.

## Working tree: stock and active prints (2026-12-28)

- Both grids retain colour names. The spool sheet copies HEX and selects an existing preset in slot 1 without editing it or opening reserve stock.
- Active assignments persist per printer, job and slot through sync, write-off and planned transitions. Beyond ΔE 25 the nearest colour must be within 40 and lead the runner-up by at least 20, with a neutral vs saturated check.
- Stock redraws preserve slot-selection feedback on the same spool and keep unsubmitted picks per active print slot. Tests cover missing metadata with positive and zero weight.
- Every active slot supports changing the assigned spool. Pending edits survive redraws. Switching the source clears its previous transition.
- Windows start notifications default to on in printer settings. Orca printing events trigger a sync. Slots wait for a material or positive weight before being marked as processed. Persisted keys prevent repeat notifications across restarts and temporary metadata loss. Windows PowerShell runs on a separate daemon thread with a 20-second timeout. The Windows PowerShell AppID and toast XML were checked locally without displaying a notification.
- Verification on 2026-12-28 passed all 259 tests, the public safety scan and the single-file build. Tests use a fake notification sender.
- The compact active-print card keeps job details, spool, consumption and the change button together on wide screens. Headless Chromium checks in both themes at eight widths (320–1280 px) found no horizontal overflow. The new layout was built but not installed in Orca.
- **Previous build:** the build before this layout update replaced the installed OrcaSlicer plugin entry (SHA-256 verified, previous copy backed up under `_Локальное/Резервные копии/2026-12-28-stock-toast-183249/`).
- Live Windows toast delivery from Orca, WebView clipboard, preset selection, theme layout and a real print transition remain to be checked.

## Current state

- **Latest commit on `main`:** `aaab03c` (2026-12-07, PR #9: `Filament Lab 2.0: spool stock for any printer, drawn spools, linked tabs`).
- **What is implemented in `main` (v2.0.0 dev):**
  - Core 5 calibration plates + preset bundle integration + nozzle variants (0.2 / 0.6 / 0.8).
  - Spool stock («Склад» tab) for any printer via Orca job journal + Moonraker adapter, drawn style-B spools, ΔE color matching, pre-print plate-weight check, linked calibration ↔ stock tabs, new flask logo.
  - All automated unit tests and dev-server mock UI previews pass in both light/dark themes.
- **Note on stale doc:** `plugin/ПЛАН-СКЛАД.md` still states "code has not been written yet", which is outdated — spool stock code was merged in PR #8 and PR #9 (`2026-12-07`).

## Working tree: planned mid-print spool transition (2026-12-18)

- During an active print, each spool view reports its exact shortage threshold, job and
  planned target. «Выбрать катушку для перехода» stores the plan before the print ends;
  the target can be changed or the plan cancelled while printing continues.
- Completed and cancelled jobs execute the plan automatically when the unrounded overrun
  is at least 0.5 g. Early cancellation removes it without changing either spool, stale
  plans are cleaned up, and the whole sync saves once. Repeated syncs do not duplicate it.
- Open and reserve targets are covered, including repeated active-print syncs with two
  open spools of the same plastic. A reserve target opens only when the transfer executes.
- Each plan executes immediately after its own job in a batch, and transferred grams are
  included in the sync total. Closing a spool removes its plans; missing jobs and invalid
  targets are cleaned up. A valid plan stays visible even after its shortage is corrected.
- **Verified:** 228 pytest checks passed; the public-safety scan and single-file build are
  clean. The built plugin completed a planned transition through its real action.
- **Installed, restart pending:** the built file replaced the installed OrcaSlicer entry
  (SHA-256 verified, previous copy backed up under `_Локальное/Резервные копии/`).
  OrcaSlicer was left running, so a restart is required to load the update live.

## Working tree: finishing a print with another spool (2026-12-18)

- An open spool with an unrounded overrun of at least 0.5 g shows its overrun and the
  last write-off. «Допечатать другой катушкой» moves that overrun to another open or
  reserve spool and finishes the empty one; «Обнулить остаток» sets the remainder to zero.
- Transferred grams are removed from every write-off since the spool anchor, newest first,
  while their Moonraker keys stay in place. Transfers linked to an Orca confirmation are
  removed with it when the matching Moonraker history arrives, preventing a second charge.
- Validation finishes before any mutation and the whole transfer is saved once. Reserve
  spools open one second before the transfer, and a fresh target anchor is strictly earlier.
- **Verified:** 213 pytest checks passed; the public-safety scan and single-file build are
  clean. A smoke test against `dist/kalibrovka.py` completed the transfer through the real
  plugin action.
- **Installed, restart pending:** the built file replaced the installed OrcaSlicer entry
  (SHA-256 verified, previous copy backed up under `_Локальное/Резервные копии/`).
  OrcaSlicer was left running, so a restart is required to load the update live.

## Working tree: Orca temporary-file permission fix (2026-12-16)

- **Cause:** `GCodeExportFinished` supplied Orca's internal preview G-code under
  `orcaslicer_model`; the stock worker opened it to estimate plate weight. OrcaSlicer
  2.5 audits plugin-created threads too, and each new temporary filename could trigger
  another filesystem permission prompt.
- **Fix:** plate processing now refuses any path with an `orcaslicer_model` path
  component before queueing or opening the file. The check is independent of user,
  drive, operating system and configured temporary directory. Explicit G-code exports
  are still processed, and network stock write-offs continue through printer history.
- **Verified:** 186 pytest checks passed; `python plugin/build.py dist/kalibrovka.py`
  succeeded; `python tools/check_public_safety.py` is clean. A smoke test against the
  built file confirmed that an internal preview is neither queued nor read.
- **Installed, restart pending:** the built file replaced the installed plugin entry,
  with the previous file backed up under `_Локальное/Резервные копии/`. The running
  OrcaSlicer was left open; a restart is required to load the fix and verify it live.

## Working tree: stock history and colour matching fix (2026-12-16)

- **Inventory cutoff:** unmatched Moonraker history older than the latest spool weighing
  is added to the skipped keys instead of the visible manual write-off queue. Hidden
  `до_открытия` history remains available for opened-since-date backfill.
- **Confident colour match:** with several open spools of one plastic, a nearly exact
  colour (ΔE ≤ 2) is selected automatically when the next candidate is at least 5 ΔE
  farther away. Identical or similarly close colours still require a manual choice.
- **Verified:** 190 pytest checks passed; the single-file build and public-safety scan
  are clean. Smoke tests against the built file covered both the inventory cutoff and
  automatic selection of white over beige and clear spools.
- **Installed, restart pending:** the installed entry matches the new build by SHA-256;
  the previous file is backed up under `_Локальное/Резервные копии/`. OrcaSlicer was
  left running, so a restart is still required to load both new stock fixes.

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
