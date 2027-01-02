# Privacy Policy — Open Screen Time

Open Screen Time does one thing: it counts how long each application is in the foreground on this computer and shows you the totals. Everything stays on this computer. There is no server, no account, no analytics and no network code in the program at all.

## What the app stores

All files live in one folder you own (or the path passed with `--data-dir` or `OPEN_SCREEN_TIME_DATA_DIR`):

| OS | Data folder |
|---|---|
| Windows | `%LOCALAPPDATA%\OpenScreenTime\` |
| macOS | `~/Library/Application Support/OpenScreenTime/` |
| Linux | `$XDG_DATA_HOME/OpenScreenTime/` (default `~/.local/share/OpenScreenTime/`) |

| File | Contents |
|---|---|
| `days/YYYY-MM-DD.json` | One file per day: `version`, `date`, `totalSecs`, `apps` (application name → seconds), `hours` (24 hourly totals). |
| `settings.json` | Idle threshold, retention window, ignored app list, and your toggles (track screen time / paused, start at login, keep running in the tray on Windows). |
| `state.json` | `lastSeenDate`, `holdUntil`, `installDate` — bookkeeping for the retention window. |

A day file looks like this and nothing more:

```json
{
 "version": 1,
 "date": "2026-12-30",
 "totalSecs": 8040.5,
 "apps": { "Code.exe": 5100.2, "chrome.exe": 2940.3 },
 "hours": [0, 0, 0, 0, 0, 0, 0, 0, 0, 310.4, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
}
```

App entries are the foreground application's executable basename on Windows and Linux (for example `code`, `firefox`) and its application bundle name without `.app` on macOS (for example `Safari`). Never a path.

## What the app does not collect

- No window titles, page titles, document names or file paths.
- No keystrokes, clipboard contents, screenshots, screen recordings or audio.
- No content of any kind.
- No account, email, name, or device fingerprint.
- No IP address, location, language, hardware or operating-system version details.
- No crash reports, usage events or session recordings.
- No sharing of your internet connection or bandwidth.

Desktop-shell infrastructure and the app itself are never counted — the tracker excludes them directly rather than storing them in your settings. On Windows that is shell hosts such as `ApplicationFrameHost.exe` and `SearchHost.exe`; on macOS the window server, Dock, Control Center, Spotlight and login window; on Linux GNOME/KDE/Xfce/MATE/Cinnamon panels, window managers and screen lockers. Anything on your ignored-apps list is never counted; that list starts empty.

## Network

There is none. The source imports no networking, HTTP, socket, or subprocess modules — the test suite (`tests/test_privacy.py`) fails the build if one is added, or if any `http://` / `https://` address appears in the source. Updates are manual: download or rebuild a newer version yourself.

## Autostart and background behaviour

- **Startup is off by default.** Turning the switch on writes one startup entry and nothing else; turning it off removes it.
  - Windows: a value named `OpenScreenTime` under `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`.
  - macOS: `~/Library/LaunchAgents/com.openscreentime.app.plist` (a LaunchAgent that runs at login in the Aqua session).
  - Linux: `$XDG_CONFIG_HOME/autostart/open-screen-time.desktop` (default `~/.config/autostart/`).
- **Keep running in the tray** applies to Windows and is on by default: closing the window hides it and tracking continues until you choose **Quit** from the tray menu. On macOS and Linux there is no tray icon; closing the window quits and stops tracking.
- **Track screen time** can be switched off in Settings → Tracking (or via **Pause tracking** in the Windows tray menu). Pausing stops counting immediately.

## Retention and deletion

Day files older than the retention window (default 90 days, range 7–3650 days) are deleted automatically. Choosing a shorter window in Settings → History asks for confirmation before older days are pruned now. **Settings → History → Delete history** asks for confirmation, then erases every day file and resets the state. Deleting the data folder listed above removes everything permanently.

## Third parties

None. The app has no runtime dependencies beyond Python's standard library and Tk, bundles no SDKs, contacts no one, and shows no ads.

## Open source

MIT licensed. Every line of code is in this repository; the claims above are enforced by automated tests and can be checked with `grep` or by reading roughly 3,800 lines of Python.
