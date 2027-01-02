"""Tkinter dashboard styled after the EarnFM Screen Time shell. One window; no web content; no network.

Design tokens mirror the original stylesheet: warm neutral surfaces, one green accent,
Segoe UI Variable (Helvetica Neue on macOS, Cantarell/DejaVu on Linux), 12/13/15/20/44 px
type scale, 4/8/12 px radii. Layout: header with Today / Week / Settings tabs, a scrolling
view, settings cards, toast, confirm dialog. Light and dark palettes follow the system app theme.
"""
from __future__ import annotations

import math
import os
import queue
import time
import tkinter as tk
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from tkinter import filedialog
from tkinter import font as tkfont
from typing import Callable

from . import __version__
from . import autostart, host
from .jsonio import write_json_atomic
from .paths import resource_path
from .settings import IDLE_MIN_RANGE, canonical_app_name, clamp, load_settings, save_settings
from .store import DayRecord, History
from .tracker import Tracker
from .tray import IS_WINDOWS as TRAY_PLATFORM, Tray

FLUSH_EVERY_SECS = 15.0
UI_REFRESH_SECS = 5.0
THEME_CHECK_SECS = 5.0
TOP_N = 8
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
TABS = ("Today", "Week", "Settings")

# English strings from the original app's bundle, verbatim where the feature exists here.
TXT = {
    "header": "Open Screen Time",
    "saved": "Saved",
    "resume": "Resume tracking",
    "paused": "Paused",
    "pausedCaption": "today. Tracking is paused, so new time isn't counted.",
    "pausedEmpty": "Tracking is paused, so no time is counted.",
    "started": "Tracking started",
    "noneYet": "No screen time yet today",
    "emptyHint": "Use your PC as usual and your time shows up here.",
    "captionFirst": "today so far. Tomorrow you'll see how today compares.",
    "captionUsual": "today, about your usual for this time of day",
    "captionMore": "today, {duration} more than usual by this time of day",
    "captionLess": "today, {duration} less than usual by this time of day",
    "throughTheDay": "Through the day",
    "appsToday": "Apps today",
    "showTop": "Show top {count}",
    "showAll": "Show all {count} apps",
    "weekEmpty": "No screen time this week yet",
    "weekEmptyHint": "Each day you use your PC adds a column here.",
    "weekToday": "Today",
    "last7": "Last 7 days",
    "dailyAverage": "Daily average",
    "notEnoughDays": "Not enough days yet",
    "averageHint": "Days you used your PC, not counting today",
    "averageLaterHint": "Shows after your first full day",
    "weekTotal": "Total this week",
    "topAppsWeek": "Top apps this week",
    "settingsTracking": "Tracking",
    "settingsTrack": "Track screen time",
    "settingsTrackHint": "You can also pause it from the tray",
    "settingsIdle": "Stop counting after",
    "settingsIdleHint": "Time without mouse or keyboard input. Fullscreen video and games keep counting.",
    "ignoredTitle": "Ignored apps",
    "ignoredPicker": "Ignore an app",
    "ignoredChoose": "Choose an app",
    "ignoredNoOthers": "No other apps yet",
    "ignoredToast": "{app} won't be counted from now on",
    "ignoredUndo": "Undo",
    "ignoredFailed": "Couldn't ignore {app}. {error}",
    "ignoredCountAgain": "Count again",
    "ignoredNone": "No ignored apps",
    "ignoredNoneHint": "Every app you use is counted",
    "ignoredHint": "Time already recorded stays in your history",
    "changeFailed": "Couldn't change that. {error}",
    "historyTitle": "History",
    "historyKeep": "Keep history for",
    "historyKeepHint": "Older days are deleted automatically",
    "pruneTitle": "Delete history older than {count} days?",
    "pruneBody": "Older days are deleted from this PC now. This can't be undone.",
    "pruneConfirm": "Delete older days",
    "historyDelete": "Delete history",
    "historyDeleteAll": "Delete all history",
    "deleteTitle": "Delete all screen time history?",
    "deleteBody": "Every recorded day on this PC is deleted, including today. This can't be undone.",
    "deleted": "History deleted",
    "deleteFailed": "Couldn't delete all of it. Some files couldn't be deleted. Close other programs using them and try again.",
    "privacy": "Your screen time is saved on this PC. Window titles are never recorded.",
    "windowsTitle": "Windows",
    "autostart": "Start with Windows",
    "autostartHint": "Starts hidden in the tray when you sign in",
    "trayKeep": "Keep running in the tray",
    "trayKeepHint": "Closing the window keeps tracking without a taskbar button",
    "dataTitle": "Your data",
    "exportLabel": "Export history",
    "exportHint": "Write every recorded day to a JSON file you choose",
    "exportButton": "Export JSON…",
    "folderLabel": "Data folder",
    "folderHint": "Days, settings and state, saved on this PC only",
    "folderButton": "Open folder",
    "exported": "Exported",
    "exportFailed": "Couldn't export. {error}",
    "openFailed": "Couldn't open the folder. {error}",
    "cancel": "Cancel",
    "notResponding": "Couldn't change that. Windows refused the registry change.",
    "settingsTrackHintNoTray": "Turn off to pause counting until you turn it back on",
    "startupTitle": "Windows",
    "startupFailed": "Couldn't change that. Windows refused the registry change.",
}

# Platform wording. Windows keeps every string exactly as shipped in 0.1.0.
if not host.IS_WINDOWS:
    TXT.update({
        "emptyHint": "Use your computer as usual and your time shows up here.",
        "weekEmptyHint": "Each day you use your computer adds a column here.",
        "pruneBody": "Older days are deleted from this computer now. This can't be undone.",
        "deleteBody": "Every recorded day on this computer is deleted, including today. This can't be undone.",
        "privacy": "Your screen time is saved on this computer. Window titles are never recorded.",
        "folderHint": "Days, settings and state, saved on this computer only",
        "startupTitle": "Startup",
        "autostart": "Start at login",
    })
if host.IS_MACOS:
    TXT.update({
        "autostartHint": "Opens when you sign in to this Mac",
        "startupFailed": "Couldn't change that. The login item couldn't be written.",
    })
elif host.IS_LINUX:
    TXT.update({
        "autostartHint": "Opens when you sign in to your desktop",
        "startupFailed": "Couldn't change that. The startup entry couldn't be written.",
    })


@dataclass(frozen=True)
class Theme:
    dark: bool
    bg: str
    surface: str
    surface_hover: str
    text: str
    muted: str
    border: str
    control_border: str
    accent: str
    accent_hover: str
    accent_fg: str
    accent_soft: str
    danger: str
    danger_hover: str
    danger_fg: str
    warning: str


LIGHT = Theme(
    False, "#F5F4F0", "#FFFFFF", "#EFEEE9", "#1B1A18", "#6B6862", "#E3E1DB", "#8A877F",
    "#0B6E55", "#095C47", "#FFFFFF", "#E3F1EC", "#B42318", "#93190F", "#FFFFFF", "#9A5B00",
)
DARK = Theme(
    True, "#1B1A18", "#24231F", "#2E2C28", "#EDEBE6", "#A3A09A", "#34322D", "#77746D",
    "#3FCBA0", "#5CD8B1", "#1B1A18", "#1F3A31", "#F0806F", "#F49A8C", "#1B1A18", "#E2A33B",
)


def detect_dark() -> bool:
    """True when the system app theme is dark (the CSS prefers-color-scheme equivalent)."""
    return host.detect_dark()


def enable_dpi_awareness() -> None:
    """Ask Windows for crisp text at the display scale instead of a stretched bitmap."""
    if os.name != "nt":
        return
    try:
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def dur(secs: float) -> str:
    """Whole minutes in app language: "3 h 12 min", "45 min", "Under 1 min", "0 min"."""
    minutes = int(max(0.0, secs) // 60)
    if minutes == 0:
        return "Under 1 min" if secs > 0 else "0 min"
    hours, mins = divmod(minutes, 60)
    return f"{hours} h {mins} min" if hours else f"{mins} min"


def dur_short(secs: float) -> str:
    """Compact form for the week columns: "3h 12m", "45m", "<1m", "0m"."""
    minutes = int(max(0.0, secs) // 60)
    if minutes == 0:
        return "<1m" if secs > 0 else "0m"
    hours, mins = divmod(minutes, 60)
    return f"{hours}h {mins}m" if hours else f"{mins}m"


def minute_label(n: int) -> str:
    return "1 minute" if n == 1 else f"{n} minutes"


def retention_label(n: int) -> str:
    return "1 year" if n == 365 else f"{n} days"


def friendly_app_name(exe: str) -> str:
    lower = exe.lower()
    stem = exe[:-4] if lower.endswith(".exe") or lower.endswith(".app") else exe
    if not stem:
        return exe
    return stem[0].upper() + stem[1:]


def plural_days(n: int) -> str:
    return "1 day" if n == 1 else f"{n} days"


def caption_for(total: float, usual: float | None) -> str:
    if usual is None:
        return TXT["captionFirst"]
    diff = total - usual
    if abs(diff) < 300:
        return TXT["captionUsual"]
    text = TXT["captionMore"] if diff > 0 else TXT["captionLess"]
    return text.format(duration=dur(abs(diff)))


def elide(font: tkfont.Font, text: str, max_width: int) -> str:
    if max_width <= 0:
        return ""
    if font.measure(text) <= max_width:
        return text
    ell = "…"
    if font.measure(ell) > max_width:
        return ell
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if font.measure(text[:mid].rstrip() + ell) <= max_width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + ell


def wrap_lines(font: tkfont.Font, text: str, max_width: int) -> list[str]:
    """Greedy word wrap with real font metrics, so dialog heights are deterministic."""
    lines: list[str] = []
    for paragraph in text.split("\n"):
        words = paragraph.split(" ")
        current = ""
        for word in words:
            candidate = word if not current else f"{current} {word}"
            if font.measure(candidate) <= max_width or not current:
                current = candidate
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines


def round_rect(canvas: tk.Canvas, x0: float, y0: float, x1: float, y1: float, r: float, **kw):
    # Sampled corner arcs as a plain polygon: Tk's smooth=True outline lets the fill paint over
    # the border on the bottom/right edges, which reads as a broken box on 1 px controls.
    r = max(0.0, min(float(r), (x1 - x0) / 2.0, (y1 - y0) / 2.0))
    if r <= 0.5:
        return canvas.create_rectangle(x0, y0, x1, y1, **kw)
    steps = max(4, min(16, int(r * 1.5) + 2))
    pts: list[float] = []
    corners = (
        (x1 - r, y0 + r, -90.0),
        (x1 - r, y1 - r, 0.0),
        (x0 + r, y1 - r, 90.0),
        (x0 + r, y0 + r, 180.0),
    )
    for cx, cy, start in corners:
        for i in range(steps + 1):
            angle = math.radians(start + 90.0 * i / steps)
            pts.append(cx + r * math.cos(angle))
            pts.append(cy + r * math.sin(angle))
    fill = kw.pop("fill", None)
    outline = kw.pop("outline", None)
    width = kw.pop("width", 1)
    item = None
    if fill:
        item = canvas.create_polygon(pts, fill=fill, outline="", **kw)
    if outline:
        # A separate closed stroke: Tk's polygon fill paints over half of its own outline on the
        # right and bottom edges, leaving a 1 px box visibly open on those sides.
        canvas.create_line(pts + [pts[0], pts[1]], fill=outline, width=max(1, int(width)),
                           joinstyle="round", capstyle="round", **kw)
    return item


class Button(tk.Canvas):
    """Canvas-drawn button with the shell's 32 px height, 8 px radius, and five variants."""

    BORDERED = ("default", "primary", "danger")

    def __init__(self, win: "MainWindow", parent: tk.Misc, text: str, on_click: Callable[[], None], *,
                 kind: str = "default", bg: str | None = None, height: int = 32, padx: int = 12,
                 disabled: bool = False, underline: bool = False) -> None:
        self.win = win
        self.kind = kind
        self.on_click = on_click
        self.text = text
        self.disabled = disabled
        self._bg = bg or win.theme.bg
        self._bh = win.px(height)
        self._padx = win.px(padx)
        self._bold = kind in ("default", "primary", "danger", "toast")
        self._font = win.font(13, "bold" if self._bold else "normal", underline=underline)
        self._bw = self._font.measure(text) + 2 * self._padx
        super().__init__(parent, width=self._bw, height=self._bh, bg=self._bg, highlightthickness=0, bd=0,
                         cursor="arrow" if disabled else "hand2", takefocus=0 if disabled else 1)
        self._pressed = False
        self._hover = False
        self.bind("<Button-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Return>", self._on_key)
        self.bind("<space>", self._on_key)
        self._draw()

    def _colors(self) -> tuple[str | None, str | None, str]:
        t = self.win.theme
        if self.disabled:
            if self.kind in self.BORDERED:
                return t.surface, t.border, t.control_border
            return None, None, t.control_border
        h = self._hover
        if self.kind == "primary":
            return (t.accent_hover, t.accent_hover, t.accent_fg) if h else (t.accent, t.accent, t.accent_fg)
        if self.kind == "danger":
            return (t.danger_hover, t.danger_hover, t.danger_fg) if h else (t.danger, t.danger, t.danger_fg)
        if self.kind == "ghost":
            return (t.surface_hover, None, t.text) if h else (None, None, t.muted)
        if self.kind == "danger_ghost":
            return (t.surface_hover, None, t.danger) if h else (None, None, t.danger)
        if self.kind == "toast":
            return None, None, t.bg
        return (t.surface_hover, t.control_border, t.text) if h else (t.surface, t.control_border, t.text)

    def _draw(self) -> None:
        self.delete("all")
        fill, outline, fg = self._colors()
        w, h = self._bw, self._bh
        if fill is not None or outline is not None:
            # The stroke stays 1 px inside the canvas edge: Tk clips a line drawn at w-0.5 on the
            # bottom and right sides, which leaves the box visibly open.
            left = 0.5 if outline is not None else 0.0
            right = 1.0 if outline is not None else 0.0
            round_rect(self, left, left, w - right, h - right, self.win.px(8),
                       fill=fill or "", outline=outline or "", width=1 if outline is not None else 0)
        self.create_text(w / 2, h / 2 + (self.win.px(1) if self._pressed else 0),
                         text=self.text, fill=fg, font=self._font)

    def _on_press(self, _event: tk.Event) -> None:
        if self.disabled:
            return
        self._pressed = True
        self._draw()

    def _on_release(self, event: tk.Event) -> None:
        if self.disabled or not self._pressed:
            return
        self._pressed = False
        self._draw()
        if 0 <= event.x <= self._bw and 0 <= event.y <= self._bh:
            self.on_click()

    def _on_enter(self, _event: tk.Event) -> None:
        if not self.disabled:
            self._hover = True
            self._draw()

    def _on_leave(self, _event: tk.Event) -> None:
        self._hover = False
        self._draw()

    def _on_key(self, _event: tk.Event) -> None:
        if not self.disabled:
            self.on_click()

    def set_text(self, text: str) -> None:
        self.text = text
        self._bw = self._font.measure(text) + 2 * self._padx
        self.configure(width=self._bw)
        self._draw()


class Switch(tk.Canvas):
    """40 x 20 pill toggle: surface + control border off, accent on, 12 px knob."""

    def __init__(self, win: "MainWindow", parent: tk.Misc, checked: bool,
                 on_change: Callable[[bool], object] | None, *, bg: str | None = None,
                 disabled: bool = False) -> None:
        self.win = win
        self.on_change = on_change
        self.checked = bool(checked)
        self.disabled = disabled
        self._bw = win.px(40)
        self._bh = win.px(20)
        super().__init__(parent, width=self._bw, height=self._bh, bg=bg or win.theme.bg, highlightthickness=0, bd=0,
                         cursor="arrow" if disabled else "hand2", takefocus=0 if disabled else 1)
        self.bind("<Button-1>", self._click)
        self.bind("<Return>", self._click)
        self.bind("<space>", self._click)
        self._draw()

    def _draw(self) -> None:
        t = self.win.theme
        self.delete("all")
        w, h = self._bw, self._bh
        if self.disabled:
            fill, outline, knob = t.surface, t.border, t.border
        elif self.checked:
            fill, outline, knob = t.accent, t.accent, t.accent_fg
        else:
            fill, outline, knob = t.surface, t.control_border, t.muted
        round_rect(self, 0.5, 0.5, w - 1.0, h - 1.0, h / 2.0 - 0.5, fill=fill, outline=outline, width=1)
        d = self.win.px(12)
        inset = self.win.px(4)
        cx = (w - inset - d / 2.0) if self.checked else (inset + d / 2.0)
        cy = h / 2.0
        self.create_oval(cx - d / 2.0, cy - d / 2.0, cx + d / 2.0, cy + d / 2.0, fill=knob, outline="")

    def _click(self, _event: tk.Event | None = None) -> None:
        if self.disabled:
            return
        new = not self.checked
        ok = self.on_change(new) if self.on_change is not None else None
        if self.winfo_exists() and ok is not False:
            self.checked = bool(ok) if isinstance(ok, bool) else new
            self._draw()


class Select(tk.Canvas):
    """32 px select box (4 px radius, control border) that opens a themed drop-down menu."""

    def __init__(self, win: "MainWindow", parent: tk.Misc, options: list[tuple[object, str]], value: object,
                 on_change: Callable[[object], None], *, bg: str | None = None, disabled: bool = False,
                 max_text_width: int | None = None) -> None:
        self.win = win
        self.options = list(options)
        self.value = value
        self.on_change = on_change
        self.disabled = disabled
        self._bg = bg or win.theme.surface
        self._font = win.font(13)
        self._hover = False
        self._menu: tk.Menu | None = None
        labels = [label for _, label in self.options] or [""]
        text_w = max(self._font.measure(s) for s in labels)
        if max_text_width is not None:
            text_w = min(text_w, win.px(max_text_width))
        self._bw = win.px(12 + 12) + text_w + win.px(8) + win.px(9)
        self._bh = win.px(32)
        self._lines = 1
        super().__init__(parent, width=self._bw, height=self._bh, bg=self._bg, highlightthickness=0, bd=0,
                         cursor="arrow" if disabled else "hand2", takefocus=0 if disabled else 1)
        self.bind("<Button-1>", self._open)
        self.bind("<Return>", self._open)
        self.bind("<space>", self._open)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self._draw()

    def _label(self) -> str:
        for opt_value, label in self.options:
            if opt_value == self.value:
                return label
        return self.options[0][1] if self.options else ""

    def _draw(self) -> None:
        t = self.win.theme
        self.delete("all")
        w, h = self._bw, self._bh
        if self.disabled:
            outline, fg, chev = t.control_border, t.muted, t.control_border
        else:
            outline = t.muted if self._hover else t.control_border
            fg, chev = t.text, t.muted
        round_rect(self, 0.5, 0.5, w - 1.0, h - 1.0, self.win.px(4), fill=t.surface, outline=outline, width=1)
        text = self._label()
        max_w = self._bw - self.win.px(12 + 12 + 8 + 9)
        self.create_text(self.win.px(12), h / 2.0, text=elide(self._font, text, max_w), anchor="w", fill=fg, font=self._font)
        cx = w - self.win.px(12 + 4)
        cy = h / 2.0
        d = self.win.px(3)
        self.create_line(cx - self.win.px(4), cy - d / 2.0, cx, cy + d / 2.0, cx + self.win.px(4), cy - d / 2.0,
                         fill=chev, width=max(1, self.win.px(1)), capstyle="round", joinstyle="round")

    def set_value(self, value: object) -> None:
        self.value = value
        if self.winfo_exists():
            self._draw()

    def _enter(self, _event: tk.Event) -> None:
        self._hover = True
        self._draw()

    def _leave(self, _event: tk.Event) -> None:
        self._hover = False
        self._draw()

    def _open(self, _event: tk.Event | None = None) -> None:
        if self.disabled or not self.options:
            return
        t = self.win.theme
        menu = tk.Menu(self, tearoff=0, bg=t.surface, fg=t.text, activebackground=t.surface_hover,
                       activeforeground=t.text, disabledforeground=t.muted, bd=0, relief="flat",
                       activeborderwidth=0, font=self.win.font(13))
        self._menu = menu
        for opt_value, label in self.options:
            menu.add_command(label=label, command=lambda v=opt_value: self._pick(v))
        try:
            menu.tk_popup(self.winfo_rootx(), self.winfo_rooty() + self.winfo_height() + self.win.px(2))
        except tk.TclError:
            pass
        finally:
            try:
                menu.grab_release()
            except tk.TclError:
                pass

    def _pick(self, value: object) -> None:
        if not self.winfo_exists():
            return
        self.on_change(value)


class Card(tk.Canvas):
    """Surface panel with a 1 px border and 8 px radius that sizes itself to its content."""

    def __init__(self, win: "MainWindow", parent: tk.Misc, *, padx: int = 16, pady: int = 4,
                 radius: int = 8) -> None:
        t = win.theme
        self.win = win
        self._surface = t.surface
        self._border = t.border
        self._radius = win.px(radius)
        self._padx = win.px(padx)
        self._pady = win.px(pady)
        self._bw = 0
        self._bh = 0
        self._want_h = 0
        super().__init__(parent, bg=t.bg, highlightthickness=0, bd=0, height=win.px(80))
        self.inner = tk.Frame(self, bg=self._surface)
        self._win = self.create_window(self._padx, self._pady, anchor="nw", window=self.inner)
        self._sync_id: str | None = None
        self.inner.bind("<Configure>", self._schedule)
        self.bind("<Configure>", self._on_canvas)
        self._sync()

    def _schedule(self, _event: tk.Event | None = None) -> None:
        if self._sync_id is None:
            self._sync_id = self.after(1, self._sync)

    def _sync(self) -> None:
        self._sync_id = None
        if not self.winfo_exists():
            return
        need = self.inner.winfo_reqheight() + 2 * self._pady
        inner_h = max(1, need - 2 * self._pady)
        self.itemconfigure(self._win, height=inner_h)
        if need != self._want_h:
            self._want_h = need
            self.configure(height=need)

    def _on_canvas(self, event: tk.Event) -> None:
        if event.width == self._bw and event.height == self._bh:
            return
        self._bw, self._bh = event.width, event.height
        self.itemconfigure(self._win, width=max(1, event.width - 2 * self._padx))
        self._redraw()
        self._schedule()

    def _redraw(self) -> None:
        self.delete("shape")
        if self._bw <= 1 or self._bh <= 1:
            return
        w, h = self._bw, self._bh
        round_rect(self, 0.5, 0.5, w - 1.0, h - 1.0, self._radius,
                   fill=self._surface, outline=self._border, width=1, tags="shape")
        self.tag_lower("shape")


class Row(tk.Frame):
    """Settings row: 13 px label with optional 12 px hint on the left, a control on the right.

    The control is built by `control_factory` with the row's own grid cell as parent; Tk
    widgets cannot be reparented, so the factory keeps them inside the row's layout.
    """

    def __init__(self, win: "MainWindow", parent: tk.Misc, label: str,
                 control_factory: Callable[[tk.Frame], tk.Misc] | None = None,
                 hint: str | None = None) -> None:
        t = win.theme
        super().__init__(parent, bg=t.surface)
        self.win = win
        self.control: tk.Misc | None = None
        self._hint: tk.Label | None = None
        inner = tk.Frame(self, bg=t.surface)
        inner.pack(fill="x", pady=win.px(8))
        inner.grid_columnconfigure(0, weight=1)
        inner.grid_rowconfigure(0, minsize=win.px(28))
        left = tk.Frame(inner, bg=t.surface)
        left.grid(row=0, column=0, sticky="w")
        tk.Label(left, text=label, bg=t.surface, fg=t.text, font=win.font(13), anchor="w",
                 justify="left").pack(anchor="w")
        if hint:
            self._hint = tk.Label(left, text=hint, bg=t.surface, fg=t.muted, font=win.font(12),
                                  anchor="w", justify="left")
            self._hint.pack(anchor="w", pady=(win.px(2), 0))
        if control_factory is not None:
            self.control = control_factory(inner)
            self.control.grid(row=0, column=1, sticky="e", padx=(win.px(12), 0))
        self._inner = inner
        inner.bind("<Configure>", self._on_resize)

    def _on_resize(self, event: tk.Event) -> None:
        if self._hint is None:
            return
        ctrl_w = self.control.winfo_reqwidth() if self.control is not None else 0
        wrap = max(self.win.px(96), event.width - ctrl_w - self.win.px(14))
        current = int(float(str(self._hint.cget("wraplength")) or 0))
        if current != wrap:
            self._hint.configure(wraplength=wrap)
            # Let Tk recompute the label's requested height now, so the card measures the wrapped row.
            self._inner.update_idletasks()
            card = self.master.master if self.master is not None else None
            scheduler = getattr(card, "_schedule", None)
            if callable(scheduler):
                scheduler()


class TabButton(tk.Canvas):
    """Header tab: 13 px label, hover surface, accent underline when selected."""

    def __init__(self, win: "MainWindow", parent: tk.Misc, label: str, on_click: Callable[[], None]) -> None:
        self.win = win
        self.label = label
        self.on_click = on_click
        self.selected = False
        self._hover = False
        pad_x = win.px(8)
        pad_top = win.px(8)
        pad_bottom = win.px(12)
        bold = win.font(13, "bold")
        line_h = max(win.font(13).metrics("linespace"), bold.metrics("linespace"))
        self._bw = max(bold.measure(label), win.font(13).measure(label)) + 2 * pad_x + win.px(4)
        self._bh = max(win.px(36), pad_top + line_h + pad_bottom + win.px(2))
        self._pad_x = pad_x
        self._pad_top = pad_top
        super().__init__(parent, width=self._bw, height=self._bh, bg=win.theme.bg, highlightthickness=0, bd=0,
                         cursor="hand2")
        self.bind("<Button-1>", lambda _e: self.on_click())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self._draw()

    def set_selected(self, selected: bool) -> None:
        if self.selected != selected:
            self.selected = selected
            self._draw()

    def _enter(self, _event: tk.Event) -> None:
        self._hover = True
        self._draw()

    def _leave(self, _event: tk.Event) -> None:
        self._hover = False
        self._draw()

    def _draw(self) -> None:
        t = self.win.theme
        self.delete("all")
        w, h = self._bw, self._bh
        if self._hover:
            round_rect(self, 0, 0, w, h + self.win.px(8), self.win.px(4), fill=t.surface_hover, outline="")
        font = self.win.font(13, "bold" if self.selected else "normal")
        fill = t.text if (self.selected or self._hover) else t.muted
        self.create_text(w / 2.0, self._pad_top, text=self.label, anchor="n", fill=fill, font=font)
        if self.selected:
            self.create_rectangle(0, h - self.win.px(2), w, h, fill=t.accent, outline="")


class ScrollArea(tk.Frame):
    """Main scrolling region: canvas + inner body, wheel scrolling, slim auto-hiding bar."""

    def __init__(self, win: "MainWindow", parent: tk.Misc) -> None:
        t = win.theme
        super().__init__(parent, bg=t.bg)
        self.win = win
        self._offset = 0.0
        self._content_h = 0
        self._view_h = 0
        self._cw = 0
        self._bar_visible = False
        self._drag: tuple[float, float, float, float] | None = None
        self.canvas = tk.Canvas(self, bg=t.bg, highlightthickness=0, bd=0, yscrollincrement=1)
        self.body = tk.Frame(self.canvas, bg=t.bg)
        self._win_item = self.canvas.create_window(0, 0, anchor="nw", window=self.body)
        self.bar = tk.Canvas(self, bg=t.bg, highlightthickness=0, bd=0, width=win.px(10))
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body.bind("<Configure>", self._on_body)
        self.canvas.bind("<Configure>", self._on_canvas)
        self.bar.bind("<Configure>", lambda _e: self._draw_thumb())
        self.bar.bind("<Button-1>", self._bar_press)
        self.bar.bind("<B1-Motion>", self._bar_drag)
        self.bar.bind("<ButtonRelease-1>", lambda _e: setattr(self, "_drag", None))
        win.root.bind_all("<MouseWheel>", self._on_wheel, add="+")
        win.root.bind_all("<Button-4>", self._on_wheel_up, add="+")
        win.root.bind_all("<Button-5>", self._on_wheel_down, add="+")
        self.bind("<Destroy>", self._on_destroy)

    def _on_destroy(self, event: tk.Event) -> None:
        if event.widget is self:
            for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                try:
                    self.win.root.unbind_all(sequence)
                except tk.TclError:
                    pass

    def _on_body(self, _event: tk.Event | None = None) -> None:
        h = self.body.winfo_reqheight()
        if h != self._content_h:
            self._content_h = h
            self._apply()

    def _on_canvas(self, event: tk.Event) -> None:
        if event.width == self._cw and event.height == self._view_h:
            return
        self._cw, self._view_h = event.width, event.height
        self.canvas.itemconfigure(self._win_item, width=max(1, event.width))
        self._apply()

    def _apply(self) -> None:
        max_off = max(0.0, self._content_h - self._view_h)
        self._offset = max(0.0, min(self._offset, max_off))
        self.canvas.configure(scrollregion=(0, 0, max(1, self._cw), self._content_h))
        if self._content_h > 0:
            self.canvas.yview_moveto(self._offset / max(1.0, self._content_h))
        overflow = self._content_h > self._view_h + 1
        if overflow and not self._bar_visible:
            self.bar.place(relx=1.0, x=-self.win.px(2), y=self.win.px(6), relheight=1.0,
                           height=-self.win.px(12), anchor="ne")
            self.bar.tk.call("raise", str(self.bar))
            self._bar_visible = True
        elif not overflow and self._bar_visible:
            self.bar.place_forget()
            self._bar_visible = False
        self._draw_thumb()

    def _draw_thumb(self) -> None:
        self.bar.delete("all")
        if not self._bar_visible or self._content_h <= self._view_h:
            return
        th = self.bar.winfo_height()
        tw = self.bar.winfo_width()
        if th <= 1:
            return
        thumb_h = max(float(self.win.px(28)), th * self._view_h / self._content_h)
        max_off = self._content_h - self._view_h
        y = (th - thumb_h) * (self._offset / max_off if max_off > 0 else 0.0)
        bar_w = float(self.win.px(6))
        x0 = max(0.0, (tw - bar_w) / 2.0)
        round_rect(self.bar, x0, y, x0 + bar_w, y + thumb_h, self.win.px(3),
                   fill=self.win.theme.border, outline="")

    def _set_offset(self, value: float) -> None:
        max_off = max(0.0, self._content_h - self._view_h)
        value = max(0.0, min(max_off, value))
        if value != self._offset:
            self._offset = value
            self.canvas.yview_moveto(self._offset / max(1.0, self._content_h))
        self._draw_thumb()

    def scroll_to_top(self) -> None:
        self._offset = 0.0
        self._set_offset(0.0)

    def _scroll_notches(self, event: tk.Event, notches: float) -> None:
        if not self.winfo_exists() or self._content_h <= self._view_h:
            return
        x0, y0 = self.winfo_rootx(), self.winfo_rooty()
        if not (x0 <= event.x_root < x0 + self.winfo_width() and y0 <= event.y_root < y0 + self.winfo_height()):
            return
        self._set_offset(self._offset - notches * self.win.px(56))

    def _on_wheel(self, event: tk.Event) -> None:
        delta = event.delta
        if delta == 0:
            return
        # Windows reports 120 units per notch; macOS reports small signed line counts.
        notches = delta / 120.0 if abs(delta) >= 120 else float(delta)
        self._scroll_notches(event, notches)

    def _on_wheel_up(self, event: tk.Event) -> None:  # X11 Button-4
        self._scroll_notches(event, 1.0)

    def _on_wheel_down(self, event: tk.Event) -> None:  # X11 Button-5
        self._scroll_notches(event, -1.0)

    def _bar_press(self, event: tk.Event) -> None:
        th = self.bar.winfo_height()
        max_off = self._content_h - self._view_h
        if th <= 1 or max_off <= 0:
            return
        thumb_h = max(float(self.win.px(28)), th * self._view_h / self._content_h)
        self._drag = (event.y_root, self._offset, th - thumb_h, max_off)

    def _bar_drag(self, event: tk.Event) -> None:
        if self._drag is None:
            return
        y0, off0, travel, max_off = self._drag
        if travel <= 0:
            return
        self._set_offset(off0 + (event.y_root - y0) * max_off / travel)



def section_title(win: "MainWindow", parent: tk.Misc, text: str) -> tk.Label:
    label = tk.Label(parent, text=text.upper(), bg=win.theme.bg, fg=win.theme.muted,
                     font=win.font(12, "bold"), anchor="w")
    label.pack(fill="x", pady=(0, win.px(4)))
    return label


def build_apps_group(view: "TodayView | WeekView", parent: tk.Misc, apps: list[tuple[str, float]],
                     title: str, show_all: bool, on_toggle: Callable[[], None]) -> None:
    """Section title, surface card of app rows with muted duration bars, optional show-all ghost button."""
    win = view.win
    t = win.theme
    wrapper = tk.Frame(parent, bg=t.bg)
    wrapper.pack(fill="x", pady=(0, win.px(24)))
    section_title(win, wrapper, title)
    card = Card(win, wrapper, padx=16, pady=8)
    card.pack(fill="x", pady=(win.px(8), 0))
    shown = apps if show_all else apps[:TOP_N]
    max_secs = max(1.0, apps[0][1]) if apps else 1.0
    body_font = win.font(13)
    meta_font = win.font(12)
    bar_h = win.px(6)
    for index, (name, secs) in enumerate(shown):
        if index > 0:
            tk.Frame(card.inner, height=1, bg=t.border, bd=0, highlightthickness=0).pack(fill="x")
        row = tk.Frame(card.inner, bg=t.surface)
        row.pack(fill="x", pady=win.px(8))
        line = tk.Frame(row, bg=t.surface)
        line.pack(fill="x")
        time_lbl = tk.Label(line, text=dur(secs), bg=t.surface, fg=t.muted, font=meta_font)
        time_lbl.pack(side="right")
        name_lbl = tk.Label(line, text=name, bg=t.surface, fg=t.text, font=body_font, anchor="w", width=1)
        name_lbl.pack(side="left", fill="x", expand=True, padx=(0, win.px(12)))

        def fit(event: tk.Event, lbl: tk.Label = name_lbl, full: str = name, tl: tk.Label = time_lbl) -> None:
            avail = event.width - tl.winfo_reqwidth() - win.px(12)
            text = elide(body_font, full, avail)
            if str(lbl.cget("text")) != text:
                lbl.configure(text=text)

        line.bind("<Configure>", fit)
        bar = tk.Canvas(row, height=bar_h, bg=t.surface, highlightthickness=0, bd=0)
        bar.pack(fill="x", pady=(win.px(4), 0))

        def draw_bar(event: tk.Event, canvas: tk.Canvas = bar, value: float = secs) -> None:
            canvas.delete("all")
            w = float(event.width)
            if w <= 1:
                return
            round_rect(canvas, 0, 0, w, bar_h, bar_h / 2.0, fill=t.border, outline="")
            frac = max(0.01, min(1.0, value / max_secs))
            fill_w = max(float(win.px(2)), w * frac)
            round_rect(canvas, 0, 0, fill_w, bar_h, bar_h / 2.0, fill=t.muted, outline="")

        bar.bind("<Configure>", draw_bar)
    if len(apps) > TOP_N:
        label = TXT["showAll"].format(count=len(apps)) if not show_all else TXT["showTop"].format(count=TOP_N)
        btn = Button(win, wrapper, label, on_toggle, kind="ghost", bg=t.bg)
        btn.pack(anchor="w", pady=(win.px(8), 0))


class TodayView(tk.Frame):
    """Today tab: hero figure + caption, 24-hour strip, top apps."""

    def __init__(self, win: "MainWindow", parent: tk.Misc) -> None:
        super().__init__(parent, bg=win.theme.bg)
        self.win = win
        self.show_all = False
        self._sig: tuple | None = None

    def render(self, force: bool = False) -> None:
        win = self.win
        today = date.today()
        paused = win.settings.paused
        total = win.history.total_for(today)
        now = datetime.now()
        usual = None if paused else win.history.usual_by_now(today, now.hour, now.minute)
        record = win.today_record()
        hours = tuple(record.hours) if record is not None else ()
        apps = win.today_apps()
        caption = caption_for(total, usual) if (not paused and total > 0) else ""
        sig = (
            paused, int(total // 60), now.hour, caption, tuple(int(h) for h in hours),
            tuple((name, int(secs // 60)) for name, secs in apps), self.show_all,
        )
        if not force and sig == self._sig:
            return
        self._sig = sig
        for child in self.winfo_children():
            child.destroy()
        t = win.theme
        if paused:
            self._hero("Paused" if total <= 0 else dur(total),
                       TXT["pausedEmpty"] if total <= 0 else TXT["pausedCaption"], button=True)
            return
        if total <= 0:
            self._empty(TXT["started"] if usual is None else TXT["noneYet"], TXT["emptyHint"])
            return
        self._hero(dur(total), caption, button=False)
        if record is not None:
            self._strip(record.hours, now.hour, paused)
        if apps:
            build_apps_group(self, self, apps, TXT["appsToday"], self.show_all, self._toggle_apps)

    def _toggle_apps(self) -> None:
        self.show_all = not self.show_all
        self.render(force=True)

    def _hero(self, figure: str, caption: str, *, button: bool) -> None:
        win = self.win
        t = win.theme
        wrap = tk.Frame(self, bg=t.bg)
        wrap.pack(fill="x", pady=(win.px(8), win.px(24)))
        tk.Label(wrap, text=figure, bg=t.bg, fg=t.text, font=win.font(44, "bold", display=True),
                 anchor="w").pack(fill="x")
        tk.Label(wrap, text=caption, bg=t.bg, fg=t.muted, font=win.font(13), anchor="w",
                 justify="left", wraplength=win.px(390)).pack(fill="x", pady=(win.px(4), 0))
        if button:
            btn = Button(win, wrap, TXT["resume"], lambda: win.set_paused(False), kind="primary")
            btn.pack(anchor="w", pady=(win.px(8), 0))

    def _empty(self, title: str, body: str) -> None:
        win = self.win
        t = win.theme
        wrap = tk.Frame(self, bg=t.bg)
        wrap.pack(fill="x", pady=(win.px(32), win.px(32)))
        tk.Label(wrap, text=title, bg=t.bg, fg=t.text, font=win.font(15, "bold"), anchor="center",
                 justify="center").pack(fill="x")
        tk.Label(wrap, text=body, bg=t.bg, fg=t.muted, font=win.font(13), anchor="center",
                 justify="center", wraplength=win.px(300)).pack(fill="x", pady=(win.px(8), 0))

    def _strip(self, hours: list[float], current_hour: int, paused: bool) -> None:
        win = self.win
        t = win.theme
        wrapper = tk.Frame(self, bg=t.bg)
        wrapper.pack(fill="x", pady=(0, win.px(24)))
        section_title(win, wrapper, TXT["throughTheDay"])
        card = Card(win, wrapper, padx=16, pady=16)
        card.pack(fill="x", pady=(win.px(8), 0))
        bar_h = win.px(56)
        axis_font = win.font(12)
        axis_h = axis_font.metrics("linespace")
        gap = win.px(2)
        total_h = bar_h + win.px(4) + axis_h
        canvas = tk.Canvas(card.inner, height=total_h, bg=t.surface, highlightthickness=0, bd=0)
        canvas.pack(fill="x")
        labels = ("12 AM", "6 AM", "12 PM", "6 PM")

        def draw(event: tk.Event) -> None:
            canvas.delete("all")
            w = float(event.width)
            if w <= 1:
                return
            col_w = (w - 23 * gap) / 24.0
            if col_w <= 0:
                return
            for hr in range(24):
                if hr > current_hour:
                    continue
                x0 = hr * (col_w + gap)
                x1 = x0 + col_w
                round_rect(canvas, x0, 0, x1, bar_h, win.px(2), fill=t.bg, outline="")
                secs = hours[hr] if hr < len(hours) else 0.0
                if secs > 0:
                    pct = max(4.0, min(100.0, secs / 3600.0 * 100.0))
                    top = bar_h * (1.0 - pct / 100.0)
                    live = hr == current_hour and not paused
                    round_rect(canvas, x0, top, x1, bar_h, win.px(2), fill=t.accent if live else t.muted, outline="")
            y = bar_h + win.px(4)
            for i, text in enumerate(labels):
                canvas.create_text(w * i / 4.0, y, text=text, anchor="nw", fill=t.muted, font=axis_font)

        canvas.bind("<Configure>", draw)


class WeekView(tk.Frame):
    """Week tab: seven-day columns, daily average and weekly total, top apps of the week."""

    def __init__(self, win: "MainWindow", parent: tk.Misc) -> None:
        super().__init__(parent, bg=win.theme.bg)
        self.win = win
        self.show_all = False
        self._sig: tuple | None = None

    def render(self, force: bool = False) -> None:
        win = self.win
        today = date.today()
        totals = win.history.week_totals(today, 7)
        apps = win.history.week_apps(today, 7)
        sig = (
            today.isoformat(), tuple((d.isoformat(), int(secs // 60)) for d, secs in totals),
            tuple((name, int(secs // 60)) for name, secs in apps), self.show_all,
        )
        if not force and sig == self._sig:
            return
        self._sig = sig
        for child in self.winfo_children():
            child.destroy()
        t = win.theme
        if sum(secs for _, secs in totals) <= 0:
            wrap = tk.Frame(self, bg=t.bg)
            wrap.pack(fill="x", pady=(win.px(32), win.px(24)))
            tk.Label(wrap, text=TXT["weekEmpty"], bg=t.bg, fg=t.text, font=win.font(15, "bold"),
                     anchor="center", justify="center").pack(fill="x")
            tk.Label(wrap, text=TXT["weekEmptyHint"], bg=t.bg, fg=t.muted, font=win.font(13),
                     anchor="center", justify="center", wraplength=win.px(300)).pack(fill="x", pady=(win.px(8), 0))
            return
        wrapper = tk.Frame(self, bg=t.bg)
        wrapper.pack(fill="x", pady=(0, win.px(24)))
        section_title(win, wrapper, TXT["last7"])
        card = Card(win, wrapper, padx=16, pady=4)
        card.pack(fill="x", pady=(win.px(8), 0))
        self._week_chart(card.inner, totals, today)
        tk.Frame(card.inner, height=1, bg=t.border).pack(fill="x")
        avg = win.history.daily_average(today, 7)
        avg_text = dur(avg) if avg is not None else TXT["notEnoughDays"]
        Row(win, card.inner, TXT["dailyAverage"],
            lambda p: tk.Label(p, text=avg_text, bg=t.surface, fg=t.text, font=win.font(13)),
            TXT["averageHint"] if avg is not None else TXT["averageLaterHint"]).pack(fill="x")
        tk.Frame(card.inner, height=1, bg=t.border).pack(fill="x")
        total = sum(secs for _, secs in totals)
        total_text = dur(total)
        Row(win, card.inner, TXT["weekTotal"],
            lambda p: tk.Label(p, text=total_text, bg=t.surface, fg=t.text, font=win.font(13))).pack(fill="x")
        apps = win.history.week_apps(today, 7)
        if apps:
            build_apps_group(self, self, apps, TXT["topAppsWeek"], self.show_all, self._toggle_apps)

    def _toggle_apps(self) -> None:
        self.show_all = not self.show_all
        self.render()

    def _week_chart(self, parent: tk.Misc, totals: list[tuple[date, float]], today: date) -> None:
        win = self.win
        t = win.theme
        font = win.font(12)
        bold = win.font(12, "bold")
        line_h = max(font.metrics("linespace"), bold.metrics("linespace"))
        value_h = int(round(win.px(12) * 2.6))
        track_h = win.px(96)
        pad_top = win.px(12)
        gap = win.px(4)
        total_h = pad_top + value_h + gap + track_h + gap + line_h + win.px(12)
        canvas = tk.Canvas(parent, height=total_h, bg=t.surface, highlightthickness=0, bd=0)
        canvas.pack(fill="x")
        max_secs = max(3600.0, max(secs for _, secs in totals))

        def draw(event: tk.Event) -> None:
            canvas.delete("all")
            w = float(event.width)
            if w <= 1:
                return
            col_w = w / 7.0
            track_y0 = pad_top + value_h + gap
            track_y1 = track_y0 + track_h
            for i, (day, secs) in enumerate(totals[:7]):
                is_today = day == today
                cx = (i + 0.5) * col_w
                tw = min(float(win.px(28)), max(2.0, col_w - float(win.px(4))))
                x0 = cx - tw / 2.0
                x1 = cx + tw / 2.0
                round_rect(canvas, x0, track_y0, x1, track_y1, win.px(4), fill=t.bg, outline="")
                if secs > 0:
                    pct = max(2.0, min(100.0, secs / max_secs * 100.0))
                    bar_h = track_h * pct / 100.0
                    round_rect(canvas, x0, track_y1 - bar_h, x1, track_y1, win.px(4),
                               fill=t.accent if is_today else t.muted, outline="")
                canvas.create_text(cx, track_y0 - gap, text=dur_short(secs) if secs > 0 else "", anchor="s",
                                   fill=t.text if is_today else t.muted, font=bold if is_today else font)
                label = TXT["weekToday"] if is_today else WEEKDAYS[day.weekday()]
                canvas.create_text(cx, track_y1 + gap, text=label, anchor="n",
                                   fill=t.text if is_today else t.muted, font=bold if is_today else font)

        canvas.bind("<Configure>", draw)


class SettingsView(tk.Frame):
    """Settings tab: Tracking, Ignored apps, History (as in the original), plus Startup and Your data."""

    def __init__(self, win: "MainWindow", parent: tk.Misc) -> None:
        super().__init__(parent, bg=win.theme.bg)
        self.win = win
        self._built: tuple | None = None
        self.keep_select: Select | None = None

    def _signature(self) -> tuple:
        s = self.win.settings
        return (
            s.paused,
            s.idle_min,
            s.retention_days,
            s.start_with_windows,
            s.close_to_tray,
            tuple(s.ignored_apps),
            tuple(name for name, _ in self.win.today_apps()),
        )

    def refresh(self) -> None:
        sig = self._signature()
        if sig != self._built:
            self._built = sig
            self.build()

    def build(self) -> None:
        for child in self.winfo_children():
            child.destroy()
        self.keep_select = None
        self._build_tracking()
        self._build_ignored()
        self._build_history()
        self._build_startup()
        self._build_data()

    def _start_group(self, title: str) -> tuple[tk.Frame, Card]:
        win = self.win
        t = win.theme
        wrapper = tk.Frame(self, bg=t.bg)
        wrapper.pack(fill="x", pady=(0, win.px(24)))
        section_title(win, wrapper, title)
        card = Card(win, wrapper, padx=16, pady=4)
        card.pack(fill="x", pady=(win.px(8), 0))
        return wrapper, card

    def _sep(self, parent: tk.Misc) -> None:
        tk.Frame(parent, height=1, bg=self.win.theme.border, bd=0, highlightthickness=0).pack(fill="x")

    def _meta_note(self, parent: tk.Misc, text: str) -> tk.Label:
        win = self.win
        label = tk.Label(parent, text=text, bg=win.theme.bg, fg=win.theme.muted, font=win.font(12),
                         anchor="w", justify="left")
        label.pack(fill="x", pady=(win.px(8), 0))

        def resize(event: tk.Event) -> None:
            if not label.winfo_exists():
                return
            wrap = max(win.px(160), event.width)
            if int(float(str(label.cget("wraplength")) or 0)) != wrap:
                label.configure(wraplength=wrap)

        parent.bind("<Configure>", resize, add="+")
        return label

    # --- controls --------------------------------------------------------

    def _build_tracking(self) -> None:
        win = self.win
        t = win.theme
        wrapper, card = self._start_group(TXT["settingsTracking"])
        track_hint = TXT["settingsTrackHint"] if TRAY_PLATFORM else TXT["settingsTrackHintNoTray"]
        Row(win, card.inner, TXT["settingsTrack"],
            lambda p: Switch(win, p, checked=not win.settings.paused,
                             on_change=lambda v: win.set_paused(not v), bg=t.surface),
            track_hint).pack(fill="x")
        self._sep(card.inner)
        current = int(win.settings.idle_min)
        choices = sorted(set([2, 3, 5, 10, current]))
        options = [(n, minute_label(n)) for n in choices]

        def on_idle(value: object) -> None:
            try:
                chosen = int(value)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                return
            win.settings.idle_min = clamp(chosen, IDLE_MIN_RANGE)
            err = win.save()
            win.toast(TXT["saved"] if err is None else TXT["changeFailed"].format(error=err))
            win.root.after_idle(self.refresh)

        Row(win, card.inner, TXT["settingsIdle"],
            lambda p: Select(win, p, options, current, on_idle, bg=t.surface),
            TXT["settingsIdleHint"]).pack(fill="x")

    def _build_ignored(self) -> None:
        win = self.win
        t = win.theme
        wrapper, card = self._start_group(TXT["ignoredTitle"])
        s = win.settings
        ignored = list(s.ignored_apps)
        if not ignored:
            Row(win, card.inner, TXT["ignoredNone"], None, TXT["ignoredNoneHint"]).pack(fill="x")
        for exe in ignored:
            self._sep(card.inner)

            def make_remove(name: str = exe) -> Callable[[], None]:
                def remove() -> None:
                    if name in win.settings.ignored_apps:
                        win.settings.ignored_apps.remove(name)
                    err = win.save()
                    if err is not None:
                        win.toast(TXT["changeFailed"].format(error=err))
                    win.root.after_idle(self.refresh)

                return remove

            Row(win, card.inner, friendly_app_name(exe),
                lambda p, cmd=make_remove(): Button(win, p, TXT["ignoredCountAgain"], cmd, kind="ghost",
                                                    bg=t.surface)).pack(fill="x")
        self._sep(card.inner)
        ignored_canon = {canonical_app_name(e) for e in ignored}
        candidates = [name for name, _ in win.today_apps() if canonical_app_name(name) not in ignored_canon]
        options: list[tuple[object, str]] = [
            (None, TXT["ignoredChoose"] if candidates else TXT["ignoredNoOthers"])
        ] + [(name, friendly_app_name(name)) for name in candidates]

        def on_pick(value: object) -> None:
            if not value:
                return
            name = str(value)
            previous = list(win.settings.ignored_apps)
            canon = canonical_app_name(name)
            if not any(canonical_app_name(e) == canon for e in previous):
                win.settings.ignored_apps.append(name)
            err = win.save()
            if err is not None:
                win.settings.ignored_apps = previous
                win.toast(TXT["changeFailed"].format(error=err))
            else:
                def undo(prev: list[str] = previous) -> None:
                    win.settings.ignored_apps = list(prev)
                    undo_err = win.save()
                    win.toast(TXT["saved"] if undo_err is None else TXT["changeFailed"].format(error=undo_err))
                    win.root.after_idle(self.refresh)

                win.toast(TXT["ignoredToast"].format(app=friendly_app_name(name)),
                          action=TXT["ignoredUndo"], on_action=undo)
            win.root.after_idle(self.refresh)

        Row(win, card.inner, TXT["ignoredPicker"],
            lambda p: Select(win, p, options, None, on_pick, bg=t.surface, disabled=not candidates,
                             max_text_width=160),
            TXT["ignoredHint"]).pack(fill="x")

    def _build_history(self) -> None:
        win = self.win
        t = win.theme
        wrapper, card = self._start_group(TXT["historyTitle"])
        current = int(win.settings.retention_days)
        choices = [30, 90, 365]
        if current not in choices:
            choices.append(current)
            choices.sort()
        options = [(n, retention_label(n)) for n in choices]

        def on_keep(value: object) -> None:
            try:
                days = int(value)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                return
            before = int(win.settings.retention_days)
            if days == before:
                return
            if days < before:
                ok = win.confirm(TXT["pruneTitle"].format(count=plural_days(days)), TXT["pruneBody"],
                                 TXT["pruneConfirm"], danger=True)
                if not ok:
                    sel = self.keep_select
                    if sel is not None and sel.winfo_exists():
                        sel.set_value(before)
                    return
            win.settings.retention_days = days
            win.history.set_retention_days(days, date.today())
            err = win.save()
            win.toast(TXT["saved"] if err is None else TXT["changeFailed"].format(error=err))
            win.root.after_idle(self.refresh)

        row = Row(win, card.inner, TXT["historyKeep"],
                  lambda p: Select(win, p, options, current, on_keep, bg=t.surface),
                  TXT["historyKeepHint"])
        row.pack(fill="x")
        self.keep_select = row.control if isinstance(row.control, Select) else None
        self._sep(card.inner)
        Row(win, card.inner, TXT["historyDeleteAll"],
            lambda p: Button(win, p, TXT["historyDelete"], self._delete_all, kind="danger_ghost",
                             bg=t.surface)).pack(fill="x")
        self._meta_note(wrapper, TXT["privacy"])

    def _build_startup(self) -> None:
        win = self.win
        t = win.theme
        wrapper, card = self._start_group(TXT["startupTitle"])
        available = autostart.AVAILABLE

        def on_autostart(value: bool) -> bool:
            want = bool(value)
            if not available:
                return False
            if want:
                autostart.enable()
            else:
                autostart.disable()
            actual = autostart.is_enabled()
            win.settings.start_with_windows = actual
            err = win.save()
            if err is not None:
                win.toast(TXT["changeFailed"].format(error=err))
            elif actual != want:
                win.toast(TXT["startupFailed"])
            else:
                win.toast(TXT["saved"])
            win.root.after_idle(self.refresh)
            return actual

        def on_tray(value: bool) -> bool:
            win.settings.close_to_tray = bool(value)
            err = win.save()
            win.toast(TXT["saved"] if err is None else TXT["changeFailed"].format(error=err))
            win.root.after_idle(self.refresh)
            return bool(value)

        Row(win, card.inner, TXT["autostart"],
            lambda p: Switch(win, p, checked=win.settings.start_with_windows, on_change=on_autostart,
                             bg=t.surface, disabled=not available),
            TXT["autostartHint"]).pack(fill="x")
        if TRAY_PLATFORM:
            self._sep(card.inner)
            Row(win, card.inner, TXT["trayKeep"],
                lambda p: Switch(win, p, checked=win.settings.close_to_tray, on_change=on_tray, bg=t.surface),
                TXT["trayKeepHint"]).pack(fill="x")

    def _build_data(self) -> None:
        win = self.win
        t = win.theme
        wrapper, card = self._start_group(TXT["dataTitle"])
        Row(win, card.inner, TXT["exportLabel"],
            lambda p: Button(win, p, TXT["exportButton"], self._export, bg=t.surface),
            TXT["exportHint"]).pack(fill="x")
        self._sep(card.inner)
        Row(win, card.inner, TXT["folderLabel"],
            lambda p: Button(win, p, TXT["folderButton"], self._open_folder, bg=t.surface),
            TXT["folderHint"]).pack(fill="x")
        self._meta_note(wrapper, f"Open Screen Time {__version__} · MIT License · No network access")

    # --- history / data actions -----------------------------------------

    def _delete_all(self) -> None:
        win = self.win
        if not win.confirm(TXT["deleteTitle"], TXT["deleteBody"], TXT["historyDelete"], danger=True):
            return
        err = win.clear_history()
        win.toast(TXT["deleted"] if err is None else TXT["deleteFailed"])
        win.root.after_idle(self.refresh)

    def _export(self) -> None:
        win = self.win
        target = filedialog.asksaveasfilename(
            parent=win.root,
            title="Export history",
            defaultextension=".json",
            initialfile=f"screen-time-{date.today().isoformat()}.json",
            filetypes=[("JSON", "*.json")],
        )
        if not target:
            return
        try:
            write_json_atomic(Path(target), win.history.export_payload())
        except OSError as exc:
            win.toast(TXT["exportFailed"].format(error=exc))
            return
        win.toast(TXT["exported"])

    def _open_folder(self) -> None:
        win = self.win
        try:
            host.open_folder(win.base)
        except OSError as exc:
            win.toast(TXT["openFailed"].format(error=exc))


class MainWindow:
    """Owns the root window, theme, tabs, toast, confirm dialog, tray and timers."""

    def __init__(self, root: tk.Tk, base: Path, start_minimized: bool = False) -> None:
        self.root = root
        self.base = Path(base)
        self.settings = load_settings(self.base)
        self.settings.start_with_windows = autostart.is_enabled()  # the OS startup entry is the truth
        if not (self.base / "settings.json").exists():
            try:
                save_settings(self.base, self.settings)  # make the defaults visible on disk
            except OSError:
                pass
        self.history = History(self.base, retention_days=self.settings.retention_days)
        self.tracker = Tracker(self.history, self.settings, host.probe, own_apps=host.own_process_names())
        self.dark = detect_dark()
        self.theme = DARK if self.dark else LIGHT
        self.scale = 1.0
        self._px_cache: dict[int, int] = {}
        self._fonts: dict[tuple[int, str, str, bool], tkfont.Font] = {}
        self._body_family = "TkDefaultFont"
        self._display_family = "TkDefaultFont"
        self.tray: Tray | None = None
        self._icon_image: tk.PhotoImage | None = None
        self._queue: queue.Queue[str] = queue.Queue()
        self._last_flush = time.monotonic()
        self._last_refresh = 0.0
        self._last_tray_sync = 0.0
        self._last_theme_check = time.monotonic()
        self._modal_open = False
        self._quitting = False
        self._storage_warned = False
        self._toast_canvas: tk.Canvas | None = None
        self._toast_after: str | None = None
        self.tab = 0
        self.shell: tk.Frame | None = None
        self.tabs: list[TabButton] = []
        self.scroll: ScrollArea | None = None
        self.today_view: TodayView | None = None
        self.week_view: WeekView | None = None
        self.settings_view: SettingsView | None = None

        self._measure()
        self._pick_families()
        self.history.day(date.today())
        self._setup_root()
        self._build_ui()
        self._start_tray()
        self._select_tab(0, force=True)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        if start_minimized and self.tray is not None:
            self.root.withdraw()
        self.root.after(150, self._pump)
        self.root.after(1000, self._tick)

    # --- metrics, fonts, theme ------------------------------------------

    def _measure(self) -> None:
        try:
            dpi_scale = float(self.root.winfo_fpixels("1i")) / 96.0
        except tk.TclError:
            dpi_scale = 1.0
        self.scale = max(1.0, min(3.0, dpi_scale))

    def px(self, value: int) -> int:
        key = int(value)
        cached = self._px_cache.get(key)
        if cached is None:
            cached = int(round(key * self.scale))
            self._px_cache[key] = cached
        return cached

    def _pick_families(self) -> None:
        try:
            families = set(tkfont.families(self.root))
        except tk.TclError:
            families = set()
        fallback = tkfont.nametofont("TkDefaultFont", root=self.root).actual("family")

        def pick(names: tuple[str, ...]) -> str:
            for name in names:
                if name in families:
                    return name
            return fallback

        if host.IS_MACOS:
            display_names = ("Helvetica Neue", "Helvetica")
            body_names = ("Helvetica Neue", "Helvetica")
        elif host.IS_LINUX:
            display_names = ("Cantarell", "Ubuntu", "Noto Sans", "DejaVu Sans", "Liberation Sans")
            body_names = display_names
        else:
            display_names = ("Segoe UI Variable Display", "Segoe UI")
            body_names = ("Segoe UI Variable Text", "Segoe UI")
        self._display_family = pick(display_names)
        self._body_family = pick(body_names)

    def font(self, size: int, weight: str = "normal", *, display: bool = False, underline: bool = False) -> tkfont.Font:
        family = self._display_family if display else self._body_family
        key = (int(size), weight, family, underline)
        cached = self._fonts.get(key)
        if cached is None:
            cached = tkfont.Font(root=self.root, family=family, size=-self.px(size), weight=weight, underline=underline)
            self._fonts[key] = cached
        return cached

    def _setup_root(self) -> None:
        root = self.root
        root.title(TXT["header"])
        root.configure(bg=self.theme.bg)
        try:
            if host.IS_WINDOWS:
                root.iconbitmap(str(resource_path("icon.ico")))
            else:
                self._icon_image = tk.PhotoImage(file=str(resource_path("icon.png")))
                root.iconphoto(True, self._icon_image)
        except (tk.TclError, OSError):
            pass
        sw = max(1, root.winfo_screenwidth())
        sh = max(1, root.winfo_screenheight())
        w = self.px(460)
        h = min(self.px(780), max(self.px(520), int(sh * 0.9)))
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 3)
        root.geometry(f"{w}x{h}+{x}+{y}")
        root.minsize(self.px(380), self.px(520))
        self._apply_titlebar()

    def _apply_titlebar(self) -> None:
        if os.name != "nt":
            return
        try:
            import ctypes
            from ctypes import wintypes

            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            if not hwnd:
                hwnd = self.root.winfo_id()
            flag = ctypes.c_int(1 if self.dark else 0)
            for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (20H1+) and its Win10 precursor
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    wintypes.HWND(hwnd), ctypes.c_uint(attr), ctypes.byref(flag), ctypes.sizeof(flag)
                )
        except (OSError, AttributeError):
            pass

    # --- layout ----------------------------------------------------------

    def _build_ui(self) -> None:
        t = self.theme
        self.shell = tk.Frame(self.root, bg=t.bg)
        shell = self.shell
        shell.pack(fill="both", expand=True)
        header = tk.Frame(shell, bg=t.bg)
        header.pack(fill="x", side="top")
        inner = tk.Frame(header, bg=t.bg)
        inner.pack(fill="x", padx=self.px(16), pady=(self.px(16), 0))
        tk.Label(inner, text=TXT["header"], bg=t.bg, fg=t.text, font=self.font(15, "bold"),
                 anchor="w").pack(side="left", anchor="s", pady=(0, self.px(12)))
        tabs_frame = tk.Frame(inner, bg=t.bg)
        tabs_frame.pack(side="right", anchor="s")
        self.tabs = []
        for index, label in enumerate(TABS):
            tab = TabButton(self, tabs_frame, label, lambda i=index: self._select_tab(i))
            tab.pack(side="left", padx=(self.px(4) if index else 0, 0))
            self.tabs.append(tab)
        tk.Frame(shell, height=1, bg=t.border, bd=0, highlightthickness=0).pack(fill="x")
        scroll = ScrollArea(self, shell)
        scroll.pack(fill="both", expand=True)
        self.scroll = scroll
        self.today_view = TodayView(self, scroll.body)
        self.week_view = WeekView(self, scroll.body)
        self.settings_view = SettingsView(self, scroll.body)

    def _select_tab(self, index: int, *, force: bool = False) -> None:
        if self.scroll is None or not self.scroll.winfo_exists():
            return
        index = max(0, min(len(TABS) - 1, int(index)))
        changed = index != self.tab
        self.tab = index
        views = (self.today_view, self.week_view, self.settings_view)
        for i, view in enumerate(views):
            if view is None:
                continue
            if i == index:
                view.pack(fill="x", padx=self.px(16), pady=(self.px(16), self.px(16)))
            else:
                view.pack_forget()
        for i, tab in enumerate(self.tabs):
            tab.set_selected(i == index)
        if changed or force:
            self.scroll.scroll_to_top()
        self._refresh_current_tab(force=True)

    def _refresh_current_tab(self, force: bool = False) -> None:
        if self._modal_open or self._quitting:
            return
        if self.tab == 0 and self.today_view is not None:
            self.today_view.render(force=force)
        elif self.tab == 1 and self.week_view is not None:
            self.week_view.render(force=force)
        elif self.tab == 2 and self.settings_view is not None:
            self.settings_view.refresh()

    def _refresh_after_change(self) -> None:
        if self._quitting:
            return
        self._refresh_current_tab(force=True)

    # --- data helpers ----------------------------------------------------

    def today_record(self) -> DayRecord | None:
        today = date.today()
        record = self.history.active_record()
        if record is not None and record.date == today.isoformat():
            return record
        return self.history.load_day(today.isoformat())

    def today_apps(self) -> list[tuple[str, float]]:
        record = self.today_record()
        if record is None:
            return []
        return sorted(((name, secs) for name, secs in record.apps.items() if secs > 0),
                      key=lambda kv: (-kv[1], kv[0]))

    def save(self) -> str | None:
        try:
            save_settings(self.base, self.settings)
        except OSError as exc:
            return str(exc)
        return None

    def set_paused(self, paused: bool) -> bool:
        paused = bool(paused)
        if self.settings.paused == paused:
            return paused
        self.settings.paused = paused
        self.tracker.reset_clock()
        err = self.save()
        if self.tray is not None:
            self.tray.update(self._tray_tooltip(), self.settings.paused)
        if err is not None:
            self.toast(TXT["changeFailed"].format(error=err))
        self.root.after_idle(self._refresh_after_change)
        return paused

    def _tray_tooltip(self) -> str:
        text = f"Open Screen Time · {dur(self.history.total_for(date.today()))} today"
        if self.settings.paused:
            text += " (paused)"
        return text

    def clear_history(self) -> str | None:
        try:
            self.history.clear_all()
        except OSError as exc:
            return str(exc)
        try:
            leftovers = [p for p in self.history.days_dir.iterdir() if p.suffix.lower() == ".json" and p.is_file()]
        except OSError:
            leftovers = []
        if self.tray is not None:
            self.tray.update(self._tray_tooltip(), self.settings.paused)
        self._refresh_current_tab(force=True)
        if leftovers:
            return "some files remain"
        return None

    # --- toast -----------------------------------------------------------

    def toast(self, message: str, action: str | None = None, on_action: Callable[[], None] | None = None,
              ms: int = 4000) -> None:
        self._dismiss_toast()
        t = self.theme
        px = self.px
        font = self.font(13)
        action_font = self.font(13, "bold", underline=True)
        pad_l = px(16)
        pad_r = px(8 if action else 16)
        gap = px(12)
        pad_action = px(12)
        msg_w = font.measure(message)
        act_w = (action_font.measure(action) + 2 * pad_action) if action else 0
        w = pad_l + msg_w + ((gap + act_w) if action else 0) + pad_r
        h = px(40)
        canvas = tk.Canvas(self.root, width=w, height=h, bg=t.bg, highlightthickness=0, bd=0)
        round_rect(canvas, 0, 0, w, h, px(8), fill=t.text, outline="")
        canvas.create_text(pad_l, h / 2.0, text=message, anchor="w", fill=t.bg, font=font)
        if action and on_action is not None:
            ax = pad_l + msg_w + gap
            item = canvas.create_text(ax + act_w / 2.0, h / 2.0, text=action, anchor="center", fill=t.bg,
                                      font=action_font)
            canvas.tag_bind(item, "<Button-1>", lambda _e: self._run_toast_action(on_action))
            canvas.configure(cursor="hand2")
        canvas.place(relx=0.5, rely=1.0, y=-px(16), anchor="s")
        canvas.tk.call("raise", str(canvas))
        self._toast_canvas = canvas
        self._toast_after = self.root.after(ms, self._dismiss_toast)

    def _run_toast_action(self, on_action: Callable[[], None]) -> None:
        self._dismiss_toast()
        on_action()

    def _dismiss_toast(self) -> None:
        if self._toast_after is not None:
            try:
                self.root.after_cancel(self._toast_after)
            except tk.TclError:
                pass
            self._toast_after = None
        if self._toast_canvas is not None:
            try:
                self._toast_canvas.destroy()
            except tk.TclError:
                pass
            self._toast_canvas = None

    # --- confirm dialog --------------------------------------------------

    def confirm(self, title: str, body: str, confirm_label: str, *, danger: bool = True,
                cancel_label: str | None = None) -> bool:
        cancel_text = cancel_label or TXT["cancel"]
        t = self.theme
        px = self.px
        card_w = px(360)
        pad = px(24)
        title_font = self.font(15, "bold")
        body_font = self.font(13)
        title_lh = title_font.metrics("linespace")
        body_lh = body_font.metrics("linespace")
        text_w = card_w - 2 * pad
        title_lines = wrap_lines(title_font, title, text_w)
        body_lines = wrap_lines(body_font, body, text_w)
        title_h = len(title_lines) * title_lh
        body_h = len(body_lines) * body_lh
        btn_h = px(32)
        gap_title = px(12)
        gap_actions = px(24)
        gap_btn = px(8)
        card_h = pad + title_h + gap_title + body_h + gap_actions + btn_h + pad

        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        dialog.overrideredirect(True)
        dialog.transient(self.root)
        transparent = "#fe00fe"
        try:
            dialog.configure(bg=transparent)
            dialog.wm_attributes("-transparentcolor", transparent)
            canvas_bg = transparent
            margin = px(16)
        except tk.TclError:
            canvas_bg = t.bg
            margin = 0
        canvas_w = card_w + 2 * margin
        canvas_h = card_h + 2 * margin
        canvas = tk.Canvas(dialog, width=canvas_w, height=canvas_h, bg=canvas_bg, highlightthickness=0, bd=0)
        canvas.pack()
        ox, oy = margin, margin
        if margin:
            round_rect(canvas, ox + 0.5, oy + 0.5, ox + card_w - 0.5, oy + card_h - 0.5, px(12),
                       fill=t.surface, outline=t.border, width=1)
        else:
            canvas.create_rectangle(ox, oy, ox + card_w, oy + card_h, fill=t.surface, outline=t.border, width=1)
        y = oy + pad
        canvas.create_text(ox + pad, y, text="\n".join(title_lines), anchor="nw", fill=t.text, font=title_font,
                           justify="left")
        y += title_h + gap_title
        canvas.create_text(ox + pad, y, text="\n".join(body_lines), anchor="nw", fill=t.muted, font=body_font,
                           justify="left")
        result = {"ok": False}

        def close(ok: bool) -> None:
            result["ok"] = bool(ok)
            try:
                dialog.grab_release()
            except tk.TclError:
                pass
            try:
                dialog.destroy()
            except tk.TclError:
                pass

        cancel_btn = Button(self, canvas, cancel_text, lambda: close(False), kind="default", bg=t.surface)
        confirm_btn = Button(self, canvas, confirm_label, lambda: close(True),
                             kind="danger" if danger else "default", bg=t.surface)
        by = oy + pad + title_h + gap_title + body_h + gap_actions
        confirm_x = ox + card_w - pad - confirm_btn.winfo_reqwidth()
        cancel_x = confirm_x - gap_btn - cancel_btn.winfo_reqwidth()
        canvas.create_window(cancel_x, by, anchor="nw", window=cancel_btn)
        canvas.create_window(confirm_x, by, anchor="nw", window=confirm_btn)
        dialog.bind("<Escape>", lambda _e: close(False))
        self.root.update_idletasks()
        rx, ry = self.root.winfo_rootx(), self.root.winfo_rooty()
        rw, rh = self.root.winfo_width(), self.root.winfo_height()
        x = max(0, rx + (rw - canvas_w) // 2)
        y_pos = max(0, ry + (rh - canvas_h) // 2)
        dialog.geometry(f"+{x}+{y_pos}")
        self._modal_open = True
        try:
            dialog.deiconify()
            dialog.lift()
            dialog.attributes("-topmost", True)
            dialog.update_idletasks()
            try:
                dialog.grab_set()
            except tk.TclError:
                pass
            cancel_btn.focus_set()
            self.root.wait_window(dialog)
        finally:
            self._modal_open = False
        return result["ok"]

    # --- timers, tray, lifecycle ----------------------------------------

    def _tick(self) -> None:
        if self._quitting:
            return
        self.tracker.tick()
        now = time.monotonic()
        if now - self._last_flush >= FLUSH_EVERY_SECS:
            self._flush_silent()
            self._last_flush = now
        if now - self._last_refresh >= UI_REFRESH_SECS:
            self._last_refresh = now
            self._refresh_current_tab()
        if self.tray is not None and now - self._last_tray_sync >= 15.0:
            self._last_tray_sync = now
            self.tray.update(self._tray_tooltip(), self.settings.paused)
        if now - self._last_theme_check >= THEME_CHECK_SECS:
            self._last_theme_check = now
            dark = detect_dark()
            if dark != self.dark and not self._modal_open:
                self._switch_theme(dark)
        self.root.after(1000, self._tick)

    def _flush_silent(self) -> None:
        try:
            self.history.flush()
        except OSError:
            if not self._storage_warned:
                self._storage_warned = True
                self.toast("Couldn't save today's screen time. Check free disk space and folder permissions.")

    def _switch_theme(self, dark: bool) -> None:
        old_tab = self.tab
        self._dismiss_toast()
        self.dark = bool(dark)
        self.theme = DARK if self.dark else LIGHT
        self._fonts.clear()
        if self.shell is not None:
            self.shell.destroy()
            self.shell = None
        self.root.configure(bg=self.theme.bg)
        self._build_ui()
        self._apply_titlebar()
        self._select_tab(old_tab, force=True)

    def _pump(self) -> None:
        if self._quitting:
            return
        try:
            while True:
                action = self._queue.get_nowait()
                if action == "open":
                    self._show_window()
                elif action == "toggle":
                    self.set_paused(not self.settings.paused)
                elif action == "quit":
                    self.quit_app()
                    return
        except queue.Empty:
            pass
        if not self._quitting:
            self.root.after(150, self._pump)

    def _show_window(self) -> None:
        if self._quitting:
            return
        self.root.deiconify()
        self.root.lift()
        try:
            self.root.focus_force()
        except tk.TclError:
            pass
        self._refresh_current_tab(force=True)

    def _start_tray(self) -> None:
        if not TRAY_PLATFORM:
            return
        self.tray = Tray(
            resource_path("icon.ico"),
            on_open=lambda: self._queue.put("open"),
            on_toggle=lambda: self._queue.put("toggle"),
            on_quit=lambda: self._queue.put("quit"),
            tooltip=self._tray_tooltip(),
            paused=self.settings.paused,
        )
        if not self.tray.start():
            self.tray = None

    def _on_close(self) -> None:
        if self.settings.close_to_tray and self.tray is not None:
            self.root.withdraw()
            return
        self.quit_app()

    def quit_app(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        try:
            self.history.flush()
        except OSError:
            pass
        self._dismiss_toast()
        if self.tray is not None:
            self.tray.stop()
            self.tray = None
        try:
            self.root.destroy()
        except tk.TclError:
            pass


def run_ui(base: Path, start_minimized: bool = False) -> int:
    enable_dpi_awareness()
    # X11 WM_CLASS from the root: Tk 8.6 publishes no _NET_WM_PID, so the tracker's Linux probe
    # recognises its own window by a class name no other Tk app uses.
    root = tk.Tk(className="OpenScreenTime") if host.IS_LINUX else tk.Tk()
    MainWindow(root, base, start_minimized=start_minimized)
    root.mainloop()
    return 0
