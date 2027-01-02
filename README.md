# Open Screen Time

A privacy-first, fully offline, open-source screen time tracker for **Windows, macOS and Linux**. It records how long each application is in the foreground, shows today and the last seven days, and keeps every byte of data on your own machine.

Zero runtime dependencies: Python 3.11+ standard library and Tk only. No network code, no telemetry, no accounts, no bundled SDKs, no background services.

[![Play the Open Screen Time promo (58 s)](assets/promo-poster.jpg)](assets/promo.mp4)

*Promo — 58 s, 1080p MP4, 13 MB: [assets/promo.mp4](assets/promo.mp4). Cut at v0.1.0 on Windows; the same interface now ships on macOS and Linux.*

The window mirrors the EarnFM "Screen Time" app it replaces: the same warm neutral surfaces, single green accent, Segoe UI Variable (Helvetica Neue on macOS, Cantarell / DejaVu Sans on Linux), light and dark palettes that follow the system app theme, and the same Today / Week / Settings layout — with its own name in the header, window title (and Windows tray), and every line underneath local and open.

## Why this exists

It is the privacy-first counterpart to the EarnFM "Screen Time" app (Tauri/Rust, 0.3.5) that this repo's sibling analysis covered. Same core job and same interface — per-app foreground time with Today / Week / Settings — stripped of everything that made the original a trade:

| | EarnFM Screen Time 0.3.5 | Open Screen Time 0.2.0 |
|---|---|---|
| Network | PostHog analytics, consent uploads, CDN DLL downloads, updater checks, ad-click confirmation | none — no network module is imported |
| Session recording | PostHog recording of the window with text and inputs unmasked | none |
| Bandwidth sharing | EarnFM Fleetshare SDK, runs while installed | none |
| Autostart | enabled by accepting consent | opt-in switch, off by default |
| Code delivery | signed updater + unsigned DLL download from CDN | manual; source is the deliverable |
| Data | install IDs, device IDs, IP-derived location, hardware, crash reports | day files with application names and seconds only |
| Dependencies | Tauri, plugin crate, Go sharing library, 21 locale bundles | Python standard library + Tk |
| License / source | proprietary, signed by TeraShift GmbH | MIT, full source |

## Features

- **Today** — left-aligned hero total with a comparison to your usual time by this hour, a 24-hour activity strip (current hour highlighted in green), and per-app rows showing duration and a muted share bar with a Show all / Show top toggle.
- **Week** — seven-day column chart with per-day totals and today highlighted, daily average across the recorded days before today, weekly total, and top apps of the week.
- **Settings** — grouped cards matching the original: Tracking (Track screen time switch, Stop counting after 2/3/5/10 minutes), Ignored apps (picker, Count again, undo toast), History (keep 30 days / 90 days / 1 year, Delete all history with confirmation), Startup (Start with Windows / Start at login, plus Keep running in the tray on Windows) and Your data (Export history to JSON, Open data folder, version line).
- **Tray icon** (Windows) with Show Open Screen Time / Pause–Resume tracking / Quit; left-click opens the window and the tooltip shows the app name and today's total.
- **Pause** from Settings → Track screen time, the Today tab's Resume tracking button, or the Windows tray menu. Pausing freezes the total and the live hour bar.
- **Pill toast** for saves and ignored-app undo, bottom center; destructive actions ask in a centered confirm dialog.
- **Light and dark themes** follow the system app theme and switch live while the app is open: Windows `AppsUseLightTheme`, macOS `AppleInterfaceStyle`, GTK settings / KDE colour scheme on Linux.
- **Clock-jump guard**: moving the system clock forward or back holds retention pruning for the size of the jump, so a clock excursion cannot wipe history.
- Single instance, atomic JSON writes, corrupt files are ignored rather than fatal.

## Run it

**Prebuilt binaries** — from the [v0.2.0 release](https://github.com/ShawarmaLeague3301/open-screen-time/releases/tag/v0.2.0):

| OS | Download | Notes |
|---|---|---|
| Windows 10/11 x64 | [OpenScreenTime.exe](https://github.com/ShawarmaLeague3301/open-screen-time/releases/download/v0.2.0/OpenScreenTime.exe) | Portable single file, no install, no admin rights. Double-click it. |
| macOS 11+ (Apple silicon) | [OpenScreenTime-macos-arm64.zip](https://github.com/ShawarmaLeague3301/open-screen-time/releases/download/v0.2.0/OpenScreenTime-macos-arm64.zip) | Unzip, drag `OpenScreenTime.app` to Applications. Builds are unsigned: first launch via right-click → Open, or `xattr -dr com.apple.quarantine OpenScreenTime.app`. |
| macOS 11+ (Intel) | [OpenScreenTime-macos-x64.zip](https://github.com/ShawarmaLeague3301/open-screen-time/releases/download/v0.2.0/OpenScreenTime-macos-x64.zip) | Same as above. |
| Linux x86_64 | [OpenScreenTime-linux-x86_64](https://github.com/ShawarmaLeague3301/open-screen-time/releases/download/v0.2.0/OpenScreenTime-linux-x86_64) | `chmod +x OpenScreenTime-linux-x86_64 && ./OpenScreenTime-linux-x86_64`. Needs an X11 session (or XWayland). |

**From source** (needs Python 3.11+ with Tk):

```powershell
# Windows
python run.pyw                 # GUI, no console window
python -m openscreentime       # after: python -m pip install .   (add PYTHONPATH=src to run from the repo)
```

```sh
# macOS (python.org or Homebrew python with Tk) and Linux (python3-tk package installed)
python3 run.pyw
python3 -m openscreentime
```

Options: `--minimized` starts hidden in the tray where a tray exists (Windows); `--data-dir PATH` stores data elsewhere; `--version`.

## Where your data lives

| OS | Folder |
|---|---|
| Windows | `%LOCALAPPDATA%\OpenScreenTime\` |
| macOS | `~/Library/Application Support/OpenScreenTime/` |
| Linux | `$XDG_DATA_HOME/OpenScreenTime/` (default `~/.local/share/OpenScreenTime/`) |

Override with `--data-dir` or the `OPEN_SCREEN_TIME_DATA_DIR` environment variable.

```
settings.json              your settings
state.json                 lastSeenDate / holdUntil / installDate
days/2026-12-30.json       one file per day
instance.lock              single-instance lock (macOS / Linux)
```

Each day file contains exactly `version`, `date`, `totalSecs`, `apps` (application name → seconds) and `hours` (24 buckets). Nothing else is recorded: no window titles, no paths, no keys, no clipboard, no screen. See [PRIVACY.md](PRIVACY.md).

## How it works

| Module | Role |
|---|---|
| `host.py` | Picks the backend for the running OS and exposes one read-only surface: `probe()`, `own_process_names()`, `detect_dark()`, `open_folder()`. |
| `win32.py` | Windows probes: `GetForegroundWindow` → `GetWindowThreadProcessId` → `QueryFullProcessImageNameW` for the exe basename; `GetLastInputInfo` for idle seconds; `AppsUseLightTheme` for the theme; `os.startfile` to open the data folder. Nothing else touches Windows. |
| `macos.py` | macOS probes through the Objective-C runtime (ctypes): `NSWorkspace.frontmostApplication` → bundle name and pid; `CGEventSourceSecondsSinceLastEventType` for idle; `NSUserDefaults` `AppleInterfaceStyle` for the theme; `NSWorkspace openURL:` for the data folder. |
| `linux.py` | Linux/X11 probes through ctypes: `_NET_ACTIVE_WINDOW` → `_NET_WM_PID` → `/proc/<pid>/exe` (fallbacks: `comm`, `WM_CLASS`); `libXss` `XScreenSaverQueryInfo` for idle; GTK/KDE config files for the theme; `libgio` `g_app_info_launch_default_for_uri` for the data folder. |
| `tracker.py` | Pure accumulator: one tick per second credits elapsed time to the foreground app unless paused, idle at/over the threshold, ignored, shell infrastructure, or this app itself. Gaps are clamped to 60 s so sleep is never counted. |
| `store.py` | Day records, atomic JSON writes, retention pruning with the clock-jump hold, aggregates (`daily_average` over prior recorded days, `usual_by_now`, `week_totals`, `week_apps`), export, clear-all. |
| `settings.py` | Typed settings with per-field validation and clamping; privacy-safe defaults. The user ignore list starts empty; desktop-shell processes (`SYSTEM_IGNORED_APPS`) are excluded by the tracker itself and migrated out of older settings files. |
| `autostart.py` | Opt-in launch at login: `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\OpenScreenTime` on Windows, `~/Library/LaunchAgents/com.openscreentime.app.plist` on macOS, `$XDG_CONFIG_HOME/autostart/open-screen-time.desktop` on Linux. |
| `tray.py` | Windows-only `Shell_NotifyIconW` tray icon and menu on a background thread; talks to Tk through a queue. |
| `ui.py` | Tkinter interface cloned from the original shell: Today / Week / Settings, canvas-drawn controls, 24-hour strip, week chart, toast, confirm dialog, runtime theme switch. |
| `single_instance.py` | Named-mutex guard on Windows, `flock` on `<data dir>/instance.lock` elsewhere, so a second launch exits quietly. |

Tracking model: while the app runs, each second is added to the foreground application's name and to the current hour bucket. When the window is hidden to the tray (Windows), tracking continues; when paused, nothing is credited. Day rollover happens at local midnight.

## Tests

```powershell
python -m unittest discover -s tests -v
```

81 tests cover the store (schema, retention, clock-jump holds, aggregates, export, clear), tracker (idle, ignored, self, pause, clamp, rollover), settings (defaults, clamps, corrupt files, shell-host migration, per-OS canonical names), autostart files and launch arguments (Windows Run value, macOS LaunchAgent plist, Linux XDG entry), single-instance guards, the data folder per OS, live read-only probes on each platform (Win32 smoke tests on Windows, `tests/test_linux_x11.py` under Xvfb + openbox on Linux, `tests/test_macos_smoke.py` on macOS), and — in `tests/test_privacy.py` — the privacy claims themselves: the package must import no networking or subprocess modules, contain no URLs or WinHTTP/WinINet APIs, call no `eval`/`exec`, declare no third-party dependencies, and write only the documented JSON keys.

CI (`.github/workflows/ci.yml`) runs the suite and builds the binaries on Windows, Linux and macOS on every push.

## Build the binaries

PyInstaller is a build-time dependency only.

```powershell
python -m pip install pyinstaller
python build.py              # one-file: dist\OpenScreenTime.exe
python build.py --onedir     # folder build
python tools\make_icon.py    # regenerate assets\icon.ico, icon.png, icon.icns (stdlib only)
```

```sh
# macOS: emits dist/OpenScreenTime.app (icns icon, com.openscreentime.app bundle id)
python3 -m pip install pyinstaller
python3 build.py
python3 build.py --target-arch arm64   # cross-build from a universal2 Python (python.org build)
```

```sh
# Linux: emits dist/OpenScreenTime (one file)
python3 -m pip install pyinstaller
python3 build.py
```

## Known limits

- **Linux tracks X11 windows only.** On a Wayland session the app runs under XWayland: XWayland applications are tracked, Wayland-native windows are not visible to X11 and show no time. `libXss` (`libxss1` on Debian/Ubuntu) provides idle time; without it idle time reads 0 and only the pause switch stops counting. Theme detection reads GTK 3/4 and KDE config files; other desktops get the light palette.
- **macOS builds are unsigned and not notarized.** Gatekeeper asks for right-click → Open on first launch, or clear the quarantine flag as shown above. Release builds are produced on GitHub's Intel macOS runner from python.org's universal2 Python: the Intel bundle is launched and checked end to end in CI, and the Apple-silicon bundle is the same build cross-targeted with `--target-arch arm64` and verified structurally (Mach-O architecture and `codesign --verify`).
- **The tray icon is Windows-only.** On macOS and Linux closing the window quits the app, so tracking stops when the window is closed.
- The app must be running to count. It does not backfill time while closed.
- Time is attributed to the foreground window's application; minimized apps and background audio/video are not counted.
- Fresh Windows builds are unsigned, so SmartScreen may ask for confirmation the first time you run the exe.
- macOS and Linux binaries are built and their test suites run in CI; this repo's author verifies the Windows build on real hardware.

## License

MIT — see [LICENSE](LICENSE).
