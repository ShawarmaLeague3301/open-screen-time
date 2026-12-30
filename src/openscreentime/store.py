"""Local-only history store: one plain JSON file per day under <data_dir>/days/.

A day file records only: the date, total tracked seconds, seconds per executable
basename, and 24 hourly buckets. Nothing else is ever written here.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from .jsonio import read_json, write_json_atomic

DAY_VERSION = 1
DAY_KEYS = ("version", "date", "totalSecs", "apps", "hours")
DAY_KEY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATE_FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.json$")
MAX_DAY_FILE_BYTES = 2 * 1024 * 1024
MAX_APPS_PER_DAY = 1000
MAX_SECS_PER_DAY = 31 * 24 * 3600.0


def _finite_nonneg(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    out = float(value)
    if not math.isfinite(out) or out < 0:
        return None
    return out


def _parse_iso(value: object) -> date | None:
    if not isinstance(value, str) or not DAY_KEY_RE.match(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _later(a: date | None, b: date) -> date:
    return b if a is None or b > a else a


@dataclass
class DayRecord:
    date: str
    total_secs: float = 0.0
    apps: dict[str, float] = field(default_factory=dict)
    hours: list[float] = field(default_factory=lambda: [0.0] * 24)

    def add(self, app: str, secs: float, hour: int) -> None:
        if secs <= 0 or not math.isfinite(secs):
            return
        hour = max(0, min(23, int(hour)))
        self.total_secs += secs
        self.apps[app] = self.apps.get(app, 0.0) + secs
        self.hours[hour] += secs

    def to_json(self) -> dict:
        apps_sorted = sorted(self.apps.items(), key=lambda kv: (-kv[1], kv[0]))
        return {
            "version": DAY_VERSION,
            "date": self.date,
            "totalSecs": round(self.total_secs, 2),
            "apps": {name: round(secs, 2) for name, secs in apps_sorted},
            "hours": [round(h, 2) for h in self.hours],
        }

    @classmethod
    def from_json(cls, data: object) -> "DayRecord | None":
        if not isinstance(data, dict) or data.get("version") != DAY_VERSION:
            return None
        iso = data.get("date")
        if _parse_iso(iso) is None:
            return None
        raw_apps = data.get("apps")
        apps: dict[str, float] = {}
        if isinstance(raw_apps, dict):
            for name, secs in list(raw_apps.items())[:MAX_APPS_PER_DAY]:
                value = _finite_nonneg(secs)
                if isinstance(name, str) and name and value is not None and value > 0:
                    apps[name] = value
        raw_hours = data.get("hours")
        hours = [0.0] * 24
        if isinstance(raw_hours, list):
            for i, item in enumerate(raw_hours[:24]):
                value = _finite_nonneg(item)
                if value is not None:
                    hours[i] = value
        total = _finite_nonneg(data.get("totalSecs"))
        if total is None:
            total = sum(apps.values())
        total = max(total, sum(apps.values()))
        if total > MAX_SECS_PER_DAY:
            return None
        return cls(date=iso, total_secs=total, apps=apps, hours=hours)


@dataclass(frozen=True)
class RetentionResult:
    held: bool
    hold_until: str
    deleted: int
    note: str


class History:
    """Owns the day files and the small clock-jump state in state.json."""

    def __init__(self, base: Path, retention_days: int = 90):
        self.base = Path(base)
        self.days_dir = self.base / "days"
        self.days_dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.base / "state.json"
        self.retention_days = int(retention_days)
        self.state = self._load_state()
        self._active: DayRecord | None = None
        self._dirty = False

    # --- state -----------------------------------------------------------

    def _load_state(self) -> dict:
        raw = read_json(self.state_path)
        state = {"version": 1, "lastSeenDate": "", "holdUntil": "", "installDate": ""}
        if isinstance(raw, dict):
            for key in ("lastSeenDate", "holdUntil", "installDate"):
                if _parse_iso(raw.get(key)) is not None:
                    state[key] = raw[key]
        return state

    def _save_state(self) -> None:
        write_json_atomic(self.state_path, self.state)

    # --- clock-jump guard + retention ------------------------------------

    def note_today(self, today: date) -> RetentionResult:
        """Record the current date. Clock jumps hold pruning for the jump size."""
        iso = today.isoformat()
        last = _parse_iso(self.state["lastSeenDate"])
        hold = _parse_iso(self.state["holdUntil"])
        note = ""
        if last is None:
            self.state["lastSeenDate"] = iso
            if _parse_iso(self.state["installDate"]) is None:
                self.state["installDate"] = iso
        elif today > last:
            jump = (today - last).days
            if jump >= 2:
                hold = _later(hold, today + timedelta(days=jump))
                note = f"date moved {jump} days since last seen; holding pruning until {hold.isoformat()}"
            self.state["lastSeenDate"] = iso
        elif today < last:
            gap = (last - today).days
            hold = _later(hold, last + timedelta(days=gap))
            note = f"date went back {gap} days; holding pruning until {hold.isoformat()}"
        if hold is not None and today > hold:
            hold = None
        self.state["holdUntil"] = hold.isoformat() if hold else ""
        self._save_state()
        deleted = 0 if hold is not None else self._prune(today)
        return RetentionResult(held=hold is not None, hold_until=self.state["holdUntil"], deleted=deleted, note=note)

    def _prune(self, today: date) -> int:
        cutoff = today - timedelta(days=self.retention_days)
        deleted = 0
        for path in self.days_dir.iterdir():
            match = DATE_FILE_RE.match(path.name)
            if not match:
                continue
            day = _parse_iso(match.group(1))
            if day is None or day >= cutoff:
                continue
            if self._active is not None and self._active.date == match.group(1):
                continue
            try:
                path.unlink()
                deleted += 1
            except OSError:
                pass
        return deleted

    def set_retention_days(self, days: int, today: date | None = None) -> int:
        self.retention_days = max(7, min(3650, int(days)))
        if today is not None and _parse_iso(self.state["holdUntil"]) is None:
            return self._prune(today)
        return 0

    # --- day access ------------------------------------------------------

    def day_path(self, iso: str) -> Path:
        if _parse_iso(iso) is None:
            raise ValueError(f"invalid day key: {iso!r}")
        return self.days_dir / f"{iso}.json"

    def load_day(self, iso: str) -> DayRecord | None:
        path = self.day_path(iso)
        try:
            if path.stat().st_size > MAX_DAY_FILE_BYTES:
                return None
        except OSError:
            return None
        record = DayRecord.from_json(read_json(path))
        if record is not None and record.date != iso:
            return None
        return record

    def day(self, today: date) -> DayRecord:
        """Return the active record for `today`, rolling over at midnight."""
        iso = today.isoformat()
        if self._active is not None and self._active.date == iso:
            return self._active
        if self._active is not None:
            self.flush()
        self.note_today(today)
        record = self.load_day(iso) or DayRecord(date=iso)
        self._active = record
        self._dirty = False
        return record

    def touch(self) -> None:
        self._dirty = True

    def flush(self) -> None:
        if self._active is not None and self._dirty:
            write_json_atomic(self.day_path(self._active.date), self._active.to_json())
            self._dirty = False

    def active_record(self) -> DayRecord | None:
        return self._active

    # --- reads / aggregates ----------------------------------------------

    def total_for(self, day: date) -> float:
        iso = day.isoformat()
        if self._active is not None and self._active.date == iso:
            return self._active.total_secs
        record = self.load_day(iso)
        return record.total_secs if record is not None else 0.0

    def _record_for(self, day: date) -> DayRecord | None:
        iso = day.isoformat()
        if self._active is not None and self._active.date == iso:
            return self._active
        return self.load_day(iso)

    def week_totals(self, today: date, days: int = 7) -> list[tuple[date, float]]:
        start = today - timedelta(days=days - 1)
        return [(start + timedelta(days=i), self.total_for(start + timedelta(days=i))) for i in range(days)]

    def daily_average(self, today: date, window: int = 7) -> float | None:
        """Mean total over the days with records in the `window` days before today.

        Days without a record are skipped, so the average reflects the days the PC was
        actually used. None until there is at least one full recorded day before today.
        """
        totals: list[float] = []
        for i in range(1, window + 1):
            record = self._record_for(today - timedelta(days=i))
            if record is not None:
                totals.append(record.total_secs)
        if not totals:
            return None
        return sum(totals) / len(totals)

    def week_apps(self, today: date, days: int = 7) -> list[tuple[str, float]]:
        """Per-app totals across the last `days` days ending today, busiest first."""
        totals: dict[str, float] = {}
        start = today - timedelta(days=days - 1)
        for i in range(days):
            record = self._record_for(start + timedelta(days=i))
            if record is None:
                continue
            for name, secs in record.apps.items():
                totals[name] = totals.get(name, 0.0) + secs
        return sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))

    def usual_by_now(self, today: date, hour: int, minute: int, window: int = 14) -> float | None:
        """Average cumulative time at this time of day across recent days that have data."""
        hour = max(0, min(23, int(hour)))
        minute = max(0, min(59, int(minute)))
        values: list[float] = []
        for i in range(1, window + 1):
            record = self._record_for(today - timedelta(days=i))
            if record is None:
                continue
            cumulative = sum(record.hours[:hour]) + record.hours[hour] * (minute / 60.0)
            values.append(cumulative)
        if not values:
            return None
        return sum(values) / len(values)

    def export_payload(self, now: datetime | None = None) -> dict:
        records: dict[str, dict] = {}
        for path in self.days_dir.iterdir():
            match = DATE_FILE_RE.match(path.name)
            if not match:
                continue
            record = self.load_day(match.group(1))
            if record is not None:
                records[record.date] = record.to_json()
        if self._active is not None:
            records[self._active.date] = self._active.to_json()
        stamp = (now or datetime.now()).astimezone().isoformat(timespec="seconds")
        return {
            "app": "Open Screen Time",
            "format": 1,
            "exportedAt": stamp,
            "days": [records[k] for k in sorted(records)],
        }

    def clear_all(self) -> int:
        """Delete every stored day and reset the clock-jump state."""
        self._active = None
        self._dirty = False
        deleted = 0
        for path in self.days_dir.iterdir():
            if DATE_FILE_RE.match(path.name):
                try:
                    path.unlink()
                    deleted += 1
                except OSError:
                    pass
        self.state = {"version": 1, "lastSeenDate": "", "holdUntil": "", "installDate": ""}
        self._save_state()
        return deleted
