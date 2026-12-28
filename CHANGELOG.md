# Changelog

All notable changes to this project are recorded here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
this project uses [Semantic Versioning](https://semver.org/).

## [Unreleased] — 2.0.0

The project becomes **Filament Lab**, a calibration tab inside OrcaSlicer 2.5.
The console calibrator is removed from `main`; it stays available under the
`v1.0.0` tag for OrcaSlicer 2.4.

### Added

- The active print list now shows every slot and lets users change its spool before write-off. Changing the source clears the previous transition plan.
- Windows notifications flag missing spool assignments and automatic choices among multiple open spools once per active slot. Disable them in the stock printer settings.

- Stock shows colour names alongside spool status, copies HEX codes and selects an existing preset in Orca's first slot.
- Active prints can be assigned to an open spool per printer and slot, including planned transitions. A clear colour lead can resolve matches up to ΔE 40 with a neutral-colour safeguard.

- **OrcaSlicer plugin** (`plugin/`, built by `plugin/build.py` into one file and
  installed through *Plugins → Install local plugin*).
- Temperature, flow, shrinkage, pressure-advance and max-flow tests open as ready
  plates on top of the printer and process selected in Orca. Tower and flow
  models are read from the OrcaSlicer installation; the shrinkage bar is the
  project's own.
- Pressure advance is measured on a tower, by height.
- Spool presets live in a local preset bundle that Orca reloads without a
  restart; nozzle variants (0.2 / 0.6 / 0.8) are estimated from the 0.4 result.
- The tab follows the filament selected in Orca, archives removed spools instead
  of deleting them, and has a filtered, paged spool list.
- Retraction is an optional test run through Orca's own *Calibration → Retraction*.
- Light and dark themes, including a themed manufacturer list in the new-spool form.
- **Spool stock** («Склад» tab):
  - each physical spool, its remaining grams and its write-offs;
  - write-offs come from the printer's Moonraker history automatically when a print ends;
  - spools that were already open when tracking started can be weighed, counted
    from the opening date, or left untracked;
  - before printing, the plate's weight is compared with what is left on the spool;
  - when a spool runs out mid-print, the overrun can be moved to the spool that finished
    the job. A reserve spool opens automatically, and the empty bobbin can be weighed;
  - a transition can also be planned while the print is still running. It executes after
    completion or late cancellation, and is discarded without changes after an early cancel.
- Drawn spools: a soft three-quarter drawing whose colour, finish (matte, silk,
  glitter, marble, wood, carbon, transparent, multicolour) and bobbin follow the
  filament. It has no text labels.

### Changed

- The panel uses OrcaSlicer's own colours and follows its light or dark theme,
  at startup and when the theme changes.
- All panel, plugin and test texts are rewritten as product copy. Errors say
  what happened, why and what to do. Built-in texts reach existing installs,
  and numbers the user entered are kept.
- New header logo, a flask on Orca's green that matches the tab icon.
- The repository is renamed to **Filament-Lab**; old links redirect.
- The max-flow result keeps a 10 % margin below the failure point (was 20 %).
- The release archive, CI and documentation now describe and build the plugin.

### Fixed

- Mid-print overrun transfers now cover all write-offs since the spool anchor, newest
  first, and remain linked to their Orca confirmation for late Moonraker reconciliation.
  The 0.5 g warning uses the unrounded remainder, and transfers save once after validation.
- OrcaSlicer's internal preview G-code below an `orcaslicer_model` directory is no
  longer opened for stock estimates. This prevents recurring file-permission prompts
  when temporary filenames change. Explicit G-code exports and Moonraker history
  remain available for stock tracking.
- Unmatched Moonraker history before the latest spool weighing is skipped instead of
  filling the manual write-off queue with prints already covered by the inventory.
- When several open spools have similar light colours, a nearly exact colour match
  with a clear distance margin is selected automatically.

### Removed

- The console calibrator: `src/`, the `.cmd` launchers, the shrinkage templates,
  its documentation and its tests.

## [1.0.0] — 2026-08-23

First public release. This is the **console calibrator for OrcaSlicer 2.4**,
kept here as history. It is not the plugin and is not maintained.

The calibration sequence, the formulas and the scales are not new — they were
worked out against real prints over many spools. What is new is that the tool
can now be used by somebody who is not its author: nothing is hard-coded to one
machine, nothing personal ships with it, and setup is a wizard rather than a
file to edit.

### Added

- **Setup wizard** (`Setup.cmd`). Finds the OrcaSlicer installation, reads its
  version, locates the Elegoo system profiles, enumerates every Orca account
  folder, lets you pick among several printer presets, picks up `print_host` if
  you already configured one, and checks it can actually write. Nothing is
  written to OrcaSlicer during setup.
- **Live OrcaSlicer workflow.** Five tests start directly from OrcaSlicer's
  Calibration menu; the project-owned shrinkage bar is included. The legacy
  `Prepare-Templates.cmd` launcher now only explains this safe workflow.
- **`Dry-Run.cmd`** — walk the entire dialog and write nothing at all.
- **`Doctor.cmd`** — read-only diagnosis of the environment.
- **`About.cmd`** — project links, and a way to support the author. The browser
  is opened only after an explicit yes.
- **Preset backups.** Every replaced preset is copied to `preset-backups\` with
  a timestamp before it is overwritten.
- **A once-a-month support note**, shown after a preset is saved successfully,
  and at no other time.

### Changed

- **User data moved to `%LOCALAPPDATA%\CentauriCarbonFilamentCalibrator\`.** The
  journal, per-spool measurements and preset backups all
  live outside the program folder, so an update cannot touch them. The original
  wrote them beside the scripts.
- **Saved Orca wizard projects are never reopened.** Their calibration mode is
  session-only. Only the project's own bare shrinkage model opens from disk.
- **Preset writes are atomic**, validated as JSON first, and confirmed by you
  with the exact path shown.
- **OrcaSlicer is asked to close, never forced.** If it does not exit within the
  timeout the program stops and asks, rather than proceeding with the state
  uncertain. The original used the same polite `taskkill`; what is new is
  refusing to continue afterwards.
- **Spool names are normalised through an allow-list** before they reach a path,
  with `..`, separators, drive letters and Windows device names refused.
- **The scales file and the code use English identifiers.** The user-facing
  prose stays Russian. The conversion was checked by running 22 000 randomised
  inputs through the old and new formulas and comparing every result.

### Fixed

- OrcaSlicer's five built-in tests now start from the live Calibration menu.
  Saved wizard projects are rejected because reopening an ordinary 3MF silently
  loses the temperature, pressure-advance, speed or retraction calibration mode.
  The project-owned shrinkage bar remains included and opens automatically.

### Security

- Nothing this project ships contains a printer address. `tools/check_public_safety.py`
  opens every `.3mf` — they are ZIP archives — and fails the build if one does.
- No telemetry of any kind.

[Unreleased]: https://github.com/ValenokMC/Filament-Lab/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/ValenokMC/Filament-Lab/releases/tag/v1.0.0
