import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import tubecal  # noqa: E402

SAMPLE = json.loads((ROOT / "tests" / "sample_tfl.json").read_text())


class TubeCalTests(unittest.TestCase):
    def test_api_events_classified(self):
        events = tubecal.events_from_api(SAMPLE)
        cats = sorted(e.category for e in events)
        self.assertEqual(cats, ["Engineering works", "Strike"])

    def test_manual_strike_deduped_against_tfl(self):
        api = tubecal.events_from_api(SAMPLE)
        manual = tubecal.events_from_strikes_file(ROOT / "strikes.json")
        merged = tubecal.merge(api, manual)
        dec17 = [e for e in merged if e.start.date().isoformat() == "2026-12-17"]
        self.assertEqual(len(dec17), 1)
        self.assertEqual(len(merged), len(api) + len(manual) - 1)

    def test_called_off_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.json"
            p.write_text(json.dumps([{"start": "2027-01-04T12:00", "end": "2027-01-05T11:59",
                                      "called_off": True}]))
            self.assertEqual(tubecal.events_from_strikes_file(p), [])

    def test_london_time_converted(self):
        manual = tubecal.events_from_strikes_file(ROOT / "strikes.json")
        self.assertEqual(manual[0].start.astimezone(timezone.utc).hour, 12)  # GMT in Dec

    def test_ics_valid_shape(self):
        events = tubecal.merge(tubecal.events_from_api(SAMPLE),
                               tubecal.events_from_strikes_file(ROOT / "strikes.json"))
        ics = tubecal.to_ics(events, "Test", datetime(2026, 12, 9, tzinfo=timezone.utc))
        self.assertTrue(ics.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertEqual(ics.count("BEGIN:VEVENT"), ics.count("END:VEVENT"))
        for line in ics.split("\r\n"):
            self.assertLessEqual(len(line.encode()), 75)

    def test_month_summaries(self):
        events = tubecal.merge(tubecal.events_from_api(SAMPLE),
                               tubecal.events_from_strikes_file(ROOT / "strikes.json"))
        now = datetime(2026, 12, 9, tzinfo=timezone.utc)
        sums = tubecal.month_summaries(events, now, datetime(2027, 2, 7, tzinfo=timezone.utc))
        self.assertEqual([s.start.month for s in sums], [12, 1, 2])
        self.assertIn("1 closure, 2 strikes", sums[0].summary)
        self.assertIn("more may be added", sums[2].description)
        ics = tubecal.to_ics(sums, "T", now)
        self.assertIn("DTSTART;VALUE=DATE:20261201", ics)


if __name__ == "__main__":
    unittest.main()
