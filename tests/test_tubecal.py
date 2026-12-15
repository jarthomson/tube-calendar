import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import tubecal  # noqa: E402

SAMPLE = json.loads((ROOT / "tests" / "sample_tfl.json").read_text())


class TubeCalTests(unittest.TestCase):
    def test_api_events_classified(self):
        cats = sorted(e.category for e in tubecal.events_from_api(SAMPLE))
        self.assertEqual(cats, ["Engineering works", "Strike"])

    def test_ics_valid_shape(self):
        events = tubecal.events_from_api(SAMPLE)
        ics = tubecal.to_ics(events, "Test", datetime(2026, 12, 9, tzinfo=timezone.utc))
        self.assertTrue(ics.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertEqual(ics.count("BEGIN:VEVENT"), 2)
        self.assertEqual(ics.count("BEGIN:VALARM"), 1)  # strike reminder only
        for line in ics.split("\r\n"):
            self.assertLessEqual(len(line.encode()), 75)

    def test_summary_page(self):
        events = tubecal.events_from_api(SAMPLE)
        now = datetime(2026, 12, 9, tzinfo=timezone.utc)
        page = tubecal.summary_html(events, now, datetime(2027, 2, 7, tzinfo=timezone.utc))
        self.assertIn("December 2026", page)
        self.assertIn("January 2027", page)
        self.assertIn("1 closure &middot; 1 strike", page)


if __name__ == "__main__":
    unittest.main()
