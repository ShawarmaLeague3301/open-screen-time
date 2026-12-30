# Open Screen Time

A privacy-first, fully offline, open-source screen time tracker for Windows. It records how long each application is in the foreground, shows today and the last seven days, and keeps every byte of data on your own machine.

Zero runtime dependencies: Python 3.11+ standard library and Tk only. No network code, no telemetry, no accounts, no bundled SDKs, no background services.

The window mirrors the EarnFM "Screen Time" app it replaces: the same warm neutral surfaces, single green accent, Segoe UI Variable type scale, light and dark palettes that follow the Windows app theme, and the same Today / Week / Settings layout — with its own name in the header, window title and tray, and every line underneath local and open.

## Why this exists

It is the privacy-first counterpart to the EarnFM "Screen Time" app (Tauri/Rust, 0.3.5) that this repo's sibling analysis covered. Same core job and same interface — per-app foreground time with Today / Week / Settings — stripped of everything that made the original a trade:

| | EarnFM Screen Time 0.3.5 | Open Screen Time 0.1.0 |
|---|---|---|
| Network | PostHog analytics, consent uploads, CDN DLL downloads, updater checks, ad-click confirmation | none — no network module is imported |
| Session recording | PostHog recording of the window with text and inputs unmasked | none |
| Bandwidth sharing | EarnFM Fleetshare SDK, runs while installed | none |
| Autostart | enabled by accepting consent | opt-in switch, off by default |
| Code delivery | signed updater + unsigned DLL download from CDN | manual; source is the deliverable |
| Data | install IDs, device IDs, IP-derived location, hardware, crash reports | day files with executable names and seconds only |
| Dependencies | Tauri, plugin crate, Go sharing library, 21 locale bundles | Python standard library + Tk |
| License / source | proprietary, signed by TeraShift GmbH | MIT, full source |

## Features

- **Today** — left-aligned hero total with a comparison to your usual time by this hour, a 24-hour activity strip (current hour highlighted in green), and per-app rows showing duration and a muted share bar with a Show all / Show top toggle.
- **Week** — seven-day column chart with per-day totals and today highlighted, daily average across the recorded days before today, weekly total, and top apps of the week.
- **Settings** — grouped cards matching the original: Tracking (Track screen time switch, Stop counting after 2/3/5/10 minutes), Ignored apps (picker, Count again, undo toast), History (keep 30 days / 90 days / 1 year, Delete all history with confirmation), plus Windows (Start with Windows, Keep running in the tray) and Your data (Export history to JSON, Open data folder, version line).
- **Tray icon** with Show Open Screen Time / Pause–Resume tracking / Quit; left-click opens the window and the tooltip shows the app name and today's total.
- **Pause** from Settings → Track screen time, the Today tab's Resume tracking button, or the tray menu. Pausing freezes the total and the live hour bar.
- **Pill toast** for saves and ignored-app undo, bottom center; destructive actions ask in a centered confirm dialog.
- **Light and dark themes** follow the Windows app theme and switch live while the app is open.
- **Clock-jump guard**: moving the system clock forward or back holds retention pruning for the size of the jump, so a clock excursion cannot wipe history.
- Single instance, atomic JSON writes, corrupt files are ignored rather than fatal.

## Run it

**Prebuilt exe** — download [OpenScreenTime.exe](https://github.com/ShawarmaLeague3301/open-screen-time/releases/download/v0.1.0/OpenScreenTime.exe) from the [v0.1.0 release](https://github.com/ShawarmaLeague3301/open-screen-time/releases/tag/v0.1.0) (portable single file, about 10 MB, no install, no admin rights). Double-click it.

**From source** (needs Python 3.11+ with Tk, which the python.org Windows installer includes):

```powershell
python run.pyw                 # GUI, no console window
python -m openscreentime       # after: python -m pip install .   (add PYTHONPATH=src to run from the repo)
```

Options: `--minimized` starts hidden in the tray; `--data-dir PATH` stores data elsewhere; `--version`.

## Where your data lives

`%LOCALAPPDATA%\OpenScreenTime\` (override with `--data-dir` or the `OPEN_SCREEN_TIME_DATA_DIR` environment variable):

```
settings.json              your settings
state.json                 lastSeenDate / holdUntil / installDate
days\2026-12-30.json       one file per day
```

Each day file contains exactly `version`, `date`, `totalSecs`, `apps` (executable basename → seconds) and `hours` (24 buckets). Nothing else is recorded: no window titles, no paths, no keys, no clipboard, no screen. See [PRIVACY.md](PRIVACY.md).

## How it works

| Module | Role |
|---|---|
| `win32.py` | Read-only probes: `GetForegroundWindow` → `GetWindowThreadProcessId` → `QueryFullProcessImageNameW` for the exe basename; `GetLastInputInfo` for idle seconds. Nothing else touches Windows. |
| `tracker.py` | Pure accumulator: one tick per second credits elapsed time to the foreground exe unless paused, idle at/over the threshold, ignored, shell infrastructure, or this app itself. Gaps are clamped to 60 s so sleep is never counted. |
| `store.py` | Day records, atomic JSON writes, retention pruning with the clock-jump hold, aggregates (`daily_average` over prior recorded days, `usual_by_now`, `week_totals`, `week_apps`), export, clear-all. |
| `settings.py` | Typed settings with per-field validation and clamping; privacy-safe defaults. The user ignore list starts empty; Windows shell hosts (`SYSTEM_IGNORED_APPS`) are excluded by the tracker itself and migrated out of older settings files. |
| `autostart.py` | Opt-in `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\OpenScreenTime` value. |
| `tray.py` | `Shell_NotifyIconW` tray icon and menu on a background thread; talks to Tk through a queue. |
| `ui.py` | Tkinter interface cloned from the original shell: Today / Week / Settings, canvas-drawn controls, 24-hour strip, week chart, toast, confirm dialog, runtime theme switch. |
| `single_instance.py` | Named-mutex guard so a second launch exits quietly. |

Tracking model: while the app runs, each second is added to the foreground executable's name and to the current hour bucket. When the window is hidden to tray, tracking continues; when paused, nothing is credited. Day rollover happens at local midnight.

## Tests

```powershell
python -m unittest discover -s tests -v
```

55 tests cover the store (schema, retention, clock-jump holds, aggregates, export, clear), tracker (idle, ignored, self, pause, clamp, rollover), settings (defaults, clamps, corrupt files, shell-host migration), autostart command, Windows probe smoke tests, and — in `tests/test_privacy.py` — the privacy claims themselves: the package must import no networking or subprocess modules, contain no URLs or WinHTTP/WinINet APIs, call no `eval`/`exec`, declare no third-party dependencies, and write only the documented JSON keys.

## Build the executable

```powershell
python -m pip install pyinstaller
python build.py              # one-file dist\OpenScreenTime.exe
python build.py --onedir     # folder build
python tools/make_icon.py    # regenerate assets\icon.ico (stdlib only)
```

## Known limits

- Foreground tracking probes are Windows-only. The store, tracker and settings are platform-independent and fully tested; on other OSes the window runs but never counts time.
- The app must be running to count. It does not backfill time while closed.
- Time is attributed to the foreground window's executable; minimized apps and background audio/video are not counted.
- Fresh builds are unsigned, so Windows SmartScreen may ask for confirmation the first time you run the exe.

## License

MIT — see [LICENSE](LICENSE).
