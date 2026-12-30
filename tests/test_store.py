from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from openscreentime.store import DAY_KEYS, DayRecord, History  # noqa: E402


def write_day(base: Path, record: DayRecord) -> None:
    days = base / "days"
    days.mkdir(parents=True, exist_ok=True)
    (days / f"{record.date}.json").write_text(json.dumps(record.to_json()), encoding="utf-8")


class DayRecordTests(unittest.TestCase):
    def test_json_shape_is_exactly_the_documented_schema(self) -> None:
        record = DayRecord(date="2026-12-30")
        record.add("Code.exe", 120.5, 9)
        record.add("Code.exe", 30.0, 10)
        record.add("chrome.exe", 60.0, 9)
        data = record.to_json()
        self.assertEqual(set(data.keys()), set(DAY_KEYS))
        self.assertEqual(data["totalSecs"], 210.5)
        self.assertEqual(list(data["apps"].keys()), ["Code.exe", "chrome.exe"])  # busiest first
        self.assertEqual(data["apps"]["Code.exe"], 150.5)
        self.assertEqual(len(data["hours"]), 24)
        self.assertEqual(data["hours"][9], 180.5)
        self.assertEqual(data["hours"][10], 30.0)

    def test_roundtrip(self) -> None:
        record = DayRecord(date="2026-12-30")
        record.add("Code.exe", 100.25, 8)
        record.add("Code.exe", 59.75, 8)
        data = json.loads(json.dumps(record.to_json()))
        again = DayRecord.from_json(data)
        self.assertIsNotNone(again)
        assert again is not None
        self.assertEqual(again.date, record.date)
        self.assertAlmostEqual(again.total_secs, 160.0)
        self.assertAlmostEqual(again.apps["Code.exe"], 160.0)
        self.assertAlmostEqual(again.hours[8], 160.0)

    def test_invalid_payloads_are_rejected(self) -> None:
        self.assertIsNone(DayRecord.from_json("nope"))
        self.assertIsNone(DayRecord.from_json({"version": 2, "date": "2026-12-30"}))
        self.assertIsNone(DayRecord.from_json({"version": 1, "date": "2026-13-99"}))
        self.assertIsNone(DayRecord.from_json({"version": 1, "date": "../../etc/passwd"}))

    def test_bad_entries_are_sanitised(self) -> None:
        data = {
            "version": 1,
            "date": "2026-12-30",
            "totalSecs": 5,
            "apps": {"Code.exe": 100, "neg.exe": -4, "txt.exe": "x", "": 9},
            "hours": [1, 2, "x"],
        }
        record = DayRecord.from_json(data)
        assert record is not None
        self.assertEqual(record.apps, {"Code.exe": 100.0})
        self.assertEqual(record.total_secs, 100.0)  # never less than the sum of apps
        self.assertEqual(record.hours[:3], [1.0, 2.0, 0.0])
        self.assertEqual(len(record.hours), 24)

    def test_absurd_total_rejected(self) -> None:
        data = {"version": 1, "date": "2026-12-30", "totalSecs": 10**9, "apps": {}, "hours": []}
        self.assertIsNone(DayRecord.from_json(data))

    def test_add_ignores_nonpositive_and_nonfinite(self) -> None:
        record = DayRecord(date="2026-12-30")
        record.add("Code.exe", 0, 1)
        record.add("Code.exe", -5, 1)
        record.add("Code.exe", float("nan"), 1)
        record.add("Code.exe", 10, 99)  # hour clamped into 0..23
        self.assertEqual(record.total_secs, 10)
        self.assertEqual(record.hours[23], 10)


class HistoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.today = date(2026, 12, 30)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_flush_and_load_roundtrip(self) -> None:
        history = History(self.base, retention_days=90)
        record = history.day(self.today)
        record.add("Code.exe", 42.0, 14)
        history.touch()
        history.flush()
        path = self.base / "days" / "2026-12-30.json"
        self.assertTrue(path.exists())
        raw = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(set(raw.keys()), set(DAY_KEYS))
        self.assertEqual(raw["apps"], {"Code.exe": 42.0})

        again = History(self.base, retention_days=90)
        loaded = again.load_day("2026-12-30")
        assert loaded is not None
        self.assertEqual(loaded.total_secs, 42.0)

    def test_corrupt_or_oversized_day_file_is_ignored(self) -> None:
        history = History(self.base, retention_days=90)
        (self.base / "days" / "2026-12-29.json").write_text("{not json", encoding="utf-8")
        self.assertIsNone(history.load_day("2026-12-29"))
        big = self.base / "days" / "2026-12-28.json"
        big.write_bytes(b" " * (2 * 1024 * 1024 + 10))
        self.assertIsNone(history.load_day("2026-12-28"))

    def test_invalid_day_key_raises(self) -> None:
        history = History(self.base, retention_days=90)
        with self.assertRaises(ValueError):
            history.day_path("../escape")

    def test_retention_prunes_only_files_older_than_window(self) -> None:
        for age in (100, 89, 5):
            day = self.today - timedelta(days=age)
            write_day(self.base, DayRecord(date=day.isoformat(), total_secs=10.0))
        history = History(self.base, retention_days=90)
        result = history.note_today(self.today)
        self.assertFalse(result.held)
        self.assertEqual(result.deleted, 1)
        remaining = sorted(p.name for p in (self.base / "days").iterdir())
        self.assertEqual(remaining, [f"{(self.today - timedelta(days=89)).isoformat()}.json", "2026-12-25.json"])

    def test_forward_clock_jump_holds_pruning_for_jump_duration(self) -> None:
        old_day = self.today - timedelta(days=200)
        history = History(self.base, retention_days=90)
        # First run: five days ago (fresh state, nothing to prune yet).
        first = history.note_today(self.today - timedelta(days=5))
        self.assertFalse(first.held)
        write_day(self.base, DayRecord(date=old_day.isoformat(), total_secs=10.0))
        # Second run: today -> 5-day jump -> held until today+5, old file untouched.
        jumped = history.note_today(self.today)
        self.assertTrue(jumped.held)
        self.assertEqual(jumped.hold_until, "2027-01-04")
        self.assertTrue((self.base / "days" / f"{old_day.isoformat()}.json").exists())
        self.assertIn("date moved 5 days", jumped.note)
        # Daily checks while the hold is active: Dec 31 .. Jan 4 (hold_until inclusive).
        for offset in range(1, 6):
            res = history.note_today(self.today + timedelta(days=offset))
            self.assertTrue(res.held, f"offset {offset}")
            self.assertEqual(res.deleted, 0)
        # Next day the hold has expired and pruning resumes.
        res = history.note_today(self.today + timedelta(days=6))
        self.assertFalse(res.held)
        self.assertEqual(res.deleted, 1)
        self.assertFalse((self.base / "days" / f"{old_day.isoformat()}.json").exists())

    def test_one_day_step_is_normal_and_prunes(self) -> None:
        old_day = self.today - timedelta(days=200)
        history = History(self.base, retention_days=90)
        history.note_today(self.today - timedelta(days=1))
        write_day(self.base, DayRecord(date=old_day.isoformat(), total_secs=10.0))
        res = history.note_today(self.today)
        self.assertFalse(res.held)
        self.assertEqual(res.deleted, 1)

    def test_backward_clock_jump_holds_pruning(self) -> None:
        old_day = self.today - timedelta(days=200)
        history = History(self.base, retention_days=90)
        history.note_today(self.today)
        write_day(self.base, DayRecord(date=old_day.isoformat(), total_secs=10.0))
        back = history.note_today(self.today - timedelta(days=3))
        self.assertTrue(back.held)
        self.assertEqual(back.hold_until, (self.today + timedelta(days=3)).isoformat())
        self.assertTrue((self.base / "days" / f"{old_day.isoformat()}.json").exists())
        # Walking the clock forward one day at a time (Dec 31, Jan 1, Jan 2) stays held.
        for offset in range(1, 4):
            res = history.note_today(self.today + timedelta(days=offset))
            self.assertTrue(res.held, f"offset {offset}")
        after = history.note_today(self.today + timedelta(days=4))
        self.assertFalse(after.held)
        self.assertEqual(after.deleted, 1)

    def test_day_rollover_flushes_previous_day(self) -> None:
        history = History(self.base, retention_days=90)
        record = history.day(self.today)
        record.add("Code.exe", 30.0, 23)
        history.touch()
        next_day = self.today + timedelta(days=1)
        new_record = history.day(next_day)
        self.assertEqual(new_record.date, next_day.isoformat())
        self.assertEqual(new_record.total_secs, 0.0)
        saved = history.load_day(self.today.isoformat())
        assert saved is not None
        self.assertEqual(saved.total_secs, 30.0)

    def test_daily_average_counts_only_days_with_records_before_today(self) -> None:
        history = History(self.base, retention_days=90)
        # Today's record must never count toward the average.
        record = history.day(self.today)
        record.add("Code.exe", 9999.0, 9)
        history.touch()
        history.flush()
        write_day(self.base, DayRecord(date=(self.today - timedelta(days=1)).isoformat(), total_secs=100.0))
        write_day(self.base, DayRecord(date=(self.today - timedelta(days=2)).isoformat(), total_secs=200.0))
        write_day(self.base, DayRecord(date=(self.today - timedelta(days=4)).isoformat(), total_secs=300.0))
        # Day -3 has no record and is skipped; day -8 falls outside the 7-day window.
        write_day(self.base, DayRecord(date=(self.today - timedelta(days=8)).isoformat(), total_secs=5000.0))
        avg = history.daily_average(self.today)
        assert avg is not None
        self.assertAlmostEqual(avg, 200.0)

    def test_daily_average_without_data_is_none(self) -> None:
        history = History(self.base, retention_days=90)
        self.assertIsNone(history.daily_average(self.today))
        # Only today recorded: still not enough days.
        record = history.day(self.today)
        record.add("Code.exe", 60.0, 9)
        history.touch()
        self.assertIsNone(history.daily_average(self.today))

    def test_week_apps_aggregates_last_seven_days(self) -> None:
        history = History(self.base, retention_days=90)
        today_rec = history.day(self.today)
        today_rec.add("Code.exe", 30.0, 9)
        history.touch()
        d1 = DayRecord(date=(self.today - timedelta(days=1)).isoformat())
        d1.add("Code.exe", 50.0, 10)
        d1.add("chrome.exe", 80.0, 11)
        write_day(self.base, d1)
        d2 = DayRecord(date=(self.today - timedelta(days=3)).isoformat())
        d2.add("chrome.exe", 20.0, 11)
        write_day(self.base, d2)
        old = DayRecord(date=(self.today - timedelta(days=7)).isoformat())
        old.add("chrome.exe", 5000.0, 11)
        write_day(self.base, old)
        apps = history.week_apps(self.today)
        self.assertEqual(apps, [("chrome.exe", 100.0), ("Code.exe", 80.0)])

    def test_usual_by_now_averages_prior_days(self) -> None:
        history = History(self.base, retention_days=90)
        d1 = self.today - timedelta(days=1)
        d2 = self.today - timedelta(days=2)
        r1 = DayRecord(date=d1.isoformat())
        r1.add("Code.exe", 3600.0, 9)  # fully in hour 9
        write_day(self.base, r1)
        r2 = DayRecord(date=d2.isoformat())
        r2.add("Code.exe", 1800.0, 9)
        r2.add("Code.exe", 1200.0, 10)
        write_day(self.base, r2)
        usual = history.usual_by_now(self.today, hour=10, minute=30)
        # day1: 3600 (hour 9 only); day2: 1800 + 1200*0.5 = 2400 -> mean 3000
        assert usual is not None
        self.assertAlmostEqual(usual, 3000.0)
        self.assertIsNone(history.usual_by_now(d2, 10, 0))  # no data before the earliest record

    def test_week_totals_and_export(self) -> None:
        history = History(self.base, retention_days=90)
        record = history.day(self.today)
        record.add("Code.exe", 60.0, 12)
        history.touch()
        history.flush()
        write_day(self.base, DayRecord(date=(self.today - timedelta(days=2)).isoformat(), total_secs=120.0))
        totals = history.week_totals(self.today, 7)
        self.assertEqual(len(totals), 7)
        self.assertEqual(totals[-1], (self.today, 60.0))
        self.assertEqual(totals[-3], (self.today - timedelta(days=2), 120.0))
        payload = history.export_payload(now=datetime(2026, 12, 30, 12, 0))
        self.assertEqual(payload["app"], "Open Screen Time")
        self.assertEqual([d["date"] for d in payload["days"]], ["2026-12-28", "2026-12-30"])

    def test_clear_all_deletes_days_and_resets_state(self) -> None:
        history = History(self.base, retention_days=90)
        record = history.day(self.today)
        record.add("Code.exe", 10.0, 1)
        history.touch()
        history.flush()
        write_day(self.base, DayRecord(date=(self.today - timedelta(days=1)).isoformat(), total_secs=5.0))
        removed = history.clear_all()
        self.assertEqual(removed, 2)
        self.assertEqual(list((self.base / "days").iterdir()), [])
        self.assertEqual(history.state["lastSeenDate"], "")
        self.assertEqual(history.state["installDate"], "")

    def test_set_retention_prunes_when_not_held(self) -> None:
        base_day = self.today - timedelta(days=40)
        write_day(self.base, DayRecord(date=base_day.isoformat(), total_secs=1.0))
        history = History(self.base, retention_days=90)
        removed = history.set_retention_days(30, self.today)
        self.assertEqual(removed, 1)
        self.assertEqual(history.retention_days, 30)
        history.set_retention_days(1, self.today)  # clamped to 7
        self.assertEqual(history.retention_days, 7)


if __name__ == "__main__":
    unittest.main()
