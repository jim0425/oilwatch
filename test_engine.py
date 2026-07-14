# Run with: python -m unittest test_engine -v
"""Engine acceptance test: the sample logbook must yield the same numbers the
personal OilWatch unit tests assert (42.0h since oil, DUE_SOON, 8 flights), proving
the desktop wrapper didn't change the math. No network, no email, no ForeFlight.
"""
import os
import unittest

import engine

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE = os.path.join(HERE, "sample_foreflight_export.csv")


class TestEngineCsvMode(unittest.TestCase):
    def test_sample_due_soon(self):
        settings = {
            "source": "csv", "csv_path": SAMPLE,
            "tail": "N2552X", "oil_date": "2026-05-15", "interval_hours": 50.0,
            "due_soon_remaining_hours": 10.0, "due_remaining_hours": 5.0,
            "notify_desktop": False, "notify_email": False,
        }
        r = engine.check_oil(settings, send=False)
        self.assertTrue(r["ok"], msg=r["error"])
        self.assertEqual(r["tier"], "DUE_SOON")
        self.assertAlmostEqual(r["hours_since"], 42.0, places=2)
        self.assertAlmostEqual(r["remaining"], 8.0, places=2)
        self.assertEqual(r["flights_counted"], 8)
        self.assertEqual(len(r["flights"]), 8)
        self.assertEqual(r["source_label"], "csv:sample_foreflight_export.csv")

    def test_bad_file_is_graceful(self):
        r = engine.check_oil({"source": "csv", "csv_path": "nope.csv",
                              "tail": "N2552X", "oil_date": "2026-05-15"}, send=False)
        self.assertFalse(r["ok"])
        self.assertTrue(r["error"])


if __name__ == "__main__":
    unittest.main()
