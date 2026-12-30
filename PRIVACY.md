# Privacy Policy — Open Screen Time

Open Screen Time does one thing: it counts how long each application is in the foreground on this PC and shows you the totals. Everything stays on this computer. There is no server, no account, no analytics and no network code in the program at all.

## What the app stores

All files live in one folder you own: `%LOCALAPPDATA%\OpenScreenTime\` (or the path passed with `--data-dir`).

| File | Contents |
|---|---|
| `days\YYYY-MM-DD.json` | One file per day: `version`, `date`, `totalSecs`, `apps` (executable file name → seconds), `hours` (24 hourly totals). |
| `settings.json` | Idle threshold, retention window, ignored app list, and your toggles (track screen time / paused, start with Windows, keep running in the tray). |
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

## What the app does not collect

- No window titles, page titles, document names or file paths.
- No keystrokes, clipboard contents, screenshots, screen recordings or audio.
- No content of any kind.
- No account, email, name, or device fingerprint.
- No IP address, location, language, hardware or Windows version details.
- No crash reports, usage events or session recordings.
- No sharing of your internet connection or bandwidth.

Process names that are Windows shell infrastructure (`ApplicationFrameHost.exe`, `SearchHost.exe`, etc.) and the app itself are never counted — the tracker excludes them directly rather than storing them in your settings. Anything on your ignored-apps list is never counted; that list starts empty.

## Network

There is none. The source imports no networking, HTTP, socket, or subprocess modules — the test suite (`tests/test_privacy.py`) fails the build if one is added, or if any `http://` / `https://` address appears in the source. Updates are manual: download or rebuild a newer version yourself.

## Autostart and background behaviour

- **Start with Windows** is off by default. Turning the switch on adds one value to `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` named `OpenScreenTime`; turning it off removes it.
- **Keep running in the tray** is on by default. Closing the window hides it and tracking continues until you choose **Quit** from the tray menu.
- **Track screen time** can be switched off in Settings → Tracking or via **Pause tracking** in the tray menu. Pausing stops counting immediately. The tray icon is always visible while running.

## Retention and deletion

Day files older than the retention window (default 90 days, range 7–3650 days) are deleted automatically. Choosing a shorter window in Settings → History asks for confirmation before older days are pruned now. **Settings → History → Delete history** asks for confirmation, then erases every day file and resets the state. Deleting the `%LOCALAPPDATA%\OpenScreenTime` folder removes everything permanently.

## Third parties

None. The app has no runtime dependencies beyond Python's standard library, bundles no SDKs, contacts no one, and shows no ads.

## Open source

MIT licensed. Every line of code is in this repository; the claims above are enforced by automated tests and can be checked with `grep` or by reading roughly 3,100 lines of Python.
