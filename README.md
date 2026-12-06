<div align="center">

# Filament Lab

**Filament calibration inside OrcaSlicer.**

[![CI](https://img.shields.io/github/actions/workflow/status/ValenokMC/OrcaSlicer-Calibration-Plugin/ci.yml?branch=main&style=flat-square)](https://github.com/ValenokMC/OrcaSlicer-Calibration-Plugin/actions)
[![OrcaSlicer](https://img.shields.io/badge/OrcaSlicer-2.5-F08A2A?style=flat-square)](#requirements)
[![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?style=flat-square&logo=windows&logoColor=white)](#requirements)
[![License](https://img.shields.io/badge/license-MIT-green?style=flat-square)](LICENSE)

**English** · [Русский](README_RU.md)

[Changelog](CHANGELOG.md) · [Support](SUPPORT.md) · [Telegram](https://t.me/SupporBiBot?start=centauri_calibrator) · [Support the author](https://pay.cloudtips.ru/p/5440d07c)

</div>

---

Filament Lab is a plugin for **OrcaSlicer 2.5**. It adds a calibration tab where
you pick a spool, open a ready test plate, then slice and print it in Orca. You
enter what you measured on the print, and the plugin saves the result into a
filament preset for that spool.

> **Screenshot placeholder:** `docs/images/panel.png`
> The Filament Lab tab inside OrcaSlicer: spool list on the left, the selected
> spool with its five tests in the middle. See [docs/images/README.md](docs/images/README.md).

> **Status: preview.** It is used for real calibrations on one Windows machine
> with an Elegoo Centauri Carbon. Several things are not verified yet, see
> [Status and known limits](#status-and-known-limits).

## Tests

| # | Test | What you enter | Preset field |
|---|---|---|---|
| 1 | **Temperature** | Temperature of the best tower block | `nozzle_temperature` |
| 2 | **Flow** | Label of the flattest tile | `filament_flow_ratio` |
| 3 | **Shrinkage** | Length of a 100 mm bar | `filament_shrink` |
| 4 | **Pressure advance** | Height of the sharpest band on the tower | `pressure_advance` |
| 5 | **Max volumetric flow** | Height where the wall starts to fail | `filament_max_volumetric_speed` |
| + | **Retraction** (optional) | Height of the cleanest step | `filament_retraction_length` |

Scales are included for PLA, PETG, PETG-CF, PETG-GF, ABS, ASA, PA and TPU.

## How it works

1. Pick a spool, or create one. The tab suggests a base preset for the material.
2. Open a test. The tab loads a ready plate into Orca, on top of the printer and
   process you have selected.
3. Slice and print the plate in Orca.
4. Enter the raw measurement: a block, a tile label, a height or a length.
5. The material scale turns it into a preset value.
   Values that make no physical sense are refused.

> **Screenshot placeholder:** `docs/images/measurement.png`
> A test card with the instruction and the measurement field filled in.

Details:

- The preset is an overlay. Only the measured fields are written.
  The rest is inherited from the base profile, so a vendor profile update does not erase a calibration.
- Temperature, flow, pressure advance and max-flow models come from your OrcaSlicer installation.
  The shrinkage bar is this project's own.
- Variants for `@0.2`, `@0.6` and `@0.8 nozzle` are derived from the 0.4 result.
  They are estimates, marked as such, and can be measured again.
- A new spool appears in Orca without a restart.
- Retraction runs through Orca's own *Calibration → Retraction*.
  The tab shows the range to enter and stores the measurement.

## Requirements

- OrcaSlicer 2.5. Earlier versions have no plugin API.
- Windows 10 or 11. macOS and Linux are not supported.
- Tested on an Elegoo Centauri Carbon with a 0.4 mm nozzle.
  Other printers depend on their Orca profile.

## Install

The first 2.x release is not published yet. The release marked *Latest* on the
[Releases page](https://github.com/ValenokMC/OrcaSlicer-Calibration-Plugin/releases)
is the old console version for OrcaSlicer 2.4, and it does not work as a plugin.
Until a 2.x release appears, [build the file from source](#build-from-source).

With the plugin file `kalibrovka.py` (in a release archive `Filament-Lab-v<version>-windows.zip`, or built from source):

1. In OrcaSlicer open **Plugins → Install local plugin**.
   In a Russian interface this is **Плагины → Установить локальный плагин**.
2. Choose `kalibrovka.py`.
3. Wait while Orca installs the libraries the plugin declares.
4. Restart Orca if you replaced an installed version.
5. Open the **Filament Lab** tab.

Recommended Orca setting: *Preferences → Load behaviour → Load all*.
Each plate then opens without the "project or geometry only" question.

## Your data

```
%APPDATA%\OrcaSlicer\kalibrovka\
├── шкалы.json      test scales per material
├── Журнал.csv      one row per calibration
├── базы.json       snapshot of base profile values
└── Катушки\        measurements and plates per spool
```

Spool presets are in `%APPDATA%\OrcaSlicer\user\<account>\_local\kalibrovka\`.

Everything stays inside Orca's own folder, because Orca asks for permission for
every file a plugin touches outside it. Removing a spool in the tab moves its data
and presets into an archive folder, it does not delete them.

The plugin makes no network connections and sends no telemetry.

## Status and known limits

Verified:

- All five plates slice for all eight materials (40 of 40 in a batch run through Orca's command line).
- A full calibration of a real spool on an Elegoo Centauri Carbon with a 0.4 mm nozzle.
- A Prusa MINI profile slices correctly. Nothing beyond that is tested on other printers.

Not verified yet:

- A clean install on a fresh Orca profile.
- A new spool while another filament is active in Orca.
- Removing a spool that is currently selected. The plugin should switch the affected slot to another profile first.
- Retraction from the tab. Orca's own test cannot be started from the plugin or given a range,
  so you open it yourself and enter the range the tab shows.

Known limits:

- The interface is Russian. An English interface is planned.
- Plates use the first filament slot. If Orca does not let the plugin switch the preset, select it in that slot by hand.
- Nozzle variants other than 0.4 are estimates until you measure them.

The working notes, in Russian, are in [plugin/СОСТОЯНИЕ.md](plugin/СОСТОЯНИЕ.md).

## Planned

Tracking of physical spools and how much filament is left on them.
It is not part of the plugin yet. A draft is in [plugin/ПЛАН-СКЛАД.md](plugin/ПЛАН-СКЛАД.md) (Russian).

## Build from source

You need Python 3.10 or newer.

```powershell
git clone https://github.com/ValenokMC/OrcaSlicer-Calibration-Plugin.git
cd OrcaSlicer-Calibration-Plugin
python plugin/build.py dist/kalibrovka.py
```

Run the checks:

```powershell
python -m pip install -r requirements-dev.txt
python -m pip install trimesh numpy shapely mapbox-earcut DracoPy scipy
python -m pytest
python tools/check_public_safety.py
python tools/build_release.py --version 0.0.0-dev
```

Code map, in Russian: [plugin/README.md](plugin/README.md). See also [CONTRIBUTING.md](CONTRIBUTING.md).

## Support the author

If the plugin is useful to you: [CloudTips](https://pay.cloudtips.ru/p/5440d07c),
or with a foreign card [Tribute](https://web.tribute.tg/d/P54).
Nothing is locked or paid for.

## License

[MIT](LICENSE) © ValenokMC. Third-party components and what is and is not
redistributed: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Not affiliated with Elegoo or the OrcaSlicer project. Both names are used to say
what this works with.
