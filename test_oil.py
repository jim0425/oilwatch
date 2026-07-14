# Run with: python -m unittest test_oil -v   (pure logic - no network, no email)
"""Unit tests for the OilWatch tier math, the ForeFlight parser, and the de-dup
engine. These cover acceptance criteria #1 (correct sum/status) and #2 (de-dup
+ reset on a new oil date) without touching email or SMTP.
"""
import os
import unittest
from datetime import date

import oil
from parser import parse_flights, sum_time_since

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE = os.path.join(HERE, "sample_foreflight_export.csv")


def _cfg(**over):
    base = dict(tail="N2552X", interval_hours=50.0, due_soon_remaining_hours=10.0,
                due_remaining_hours=5.0, alert_to="x@y", alert_cc="",
                oil_changes=[{"date": "2026-05-15"}])
    base.update(over)
    return oil.Config(**base)


class TestParserAndSum(unittest.TestCase):
    def setUp(self):
        with open(SAMPLE, "rb") as fh:
            self.flights = parse_flights(fh.read())

    def test_parses_both_tables(self):
        # 11 flight rows total in the sample (2 pre-oil + 8 post-oil N2552X + 1 N12345)
        self.assertEqual(len(self.flights), 11)

    def test_sum_excludes_pre_oil_and_other_tail(self):
        total, included = sum_time_since(self.flights, "N2552X", date(2026, 5, 15))
        # 7.5+5.0+2.0+6.0+4.0+8.0+5.5+4.0 = 42.0
        self.assertAlmostEqual(total, 42.0, places=2)
        self.assertEqual(len(included), 8)
        # the N12345 flight and the two pre-oil N2552X flights are excluded
        self.assertTrue(all(f.aircraft_id == "N2552X" for f in included))
        self.assertTrue(all(f.flight_date > date(2026, 5, 15) for f in included))

    def test_status_is_due_soon(self):
        total, included = sum_time_since(self.flights, "N2552X", date(2026, 5, 15))
        st = oil.assess(total, len(included), _cfg())
        self.assertEqual(st.tier, oil.DUE_SOON)
        self.assertAlmostEqual(st.remaining, 8.0, places=2)


class TestClassify(unittest.TestCase):
    def test_tiers(self):
        c = _cfg()
        self.assertEqual(oil.classify(10.0, c), oil.OK)        # 40 remaining
        self.assertEqual(oil.classify(39.9, c), oil.OK)        # 10.1 remaining
        self.assertEqual(oil.classify(40.0, c), oil.DUE_SOON)  # 10 remaining
        self.assertEqual(oil.classify(45.0, c), oil.DUE)       # 5 remaining
        self.assertEqual(oil.classify(50.0, c), oil.OVERDUE)   # 0 remaining
        self.assertEqual(oil.classify(57.3, c), oil.OVERDUE)   # negative


class TestDedupEngine(unittest.TestCase):
    def test_escalation_only_fires_once_per_tier(self):
        c = _cfg()
        state = {"oil_date": "2026-05-15", "alerted_tier": None}

        # First time we hit DUE_SOON -> should alert.
        st = oil.assess(42.0, 8, c)            # DUE_SOON
        state = oil.reconcile_state(state, st)
        self.assertTrue(oil.should_alert(state, st))
        state = oil.update_state(state, st, sent=True)

        # Still DUE_SOON next run -> must NOT re-send.
        st2 = oil.assess(43.0, 9, c)           # still DUE_SOON
        state = oil.reconcile_state(state, st2)
        self.assertFalse(oil.should_alert(state, st2))

        # Escalates to DUE -> alerts again.
        st3 = oil.assess(46.0, 10, c)          # DUE
        state = oil.reconcile_state(state, st3)
        self.assertTrue(oil.should_alert(state, st3))
        state = oil.update_state(state, st3, sent=True)

        # Escalates to OVERDUE -> alerts again.
        st4 = oil.assess(51.0, 11, c)          # OVERDUE
        state = oil.reconcile_state(state, st4)
        self.assertTrue(oil.should_alert(state, st4))

    def test_new_oil_date_resets(self):
        c_new = _cfg(oil_changes=[{"date": "2026-05-15"}, {"date": "2026-07-01"}])
        # Previously alerted at OVERDUE under the old cycle.
        state = {"oil_date": "2026-05-15", "alerted_tier": "OVERDUE"}
        st = oil.assess(12.0, 3, c_new)        # fresh cycle, only 12h -> OK
        state = oil.reconcile_state(state, st)
        self.assertIsNone(state["alerted_tier"])   # reset happened
        self.assertEqual(state["oil_date"], "2026-07-01")
        # Climbing back into DUE_SOON on the NEW cycle should alert again.
        st2 = oil.assess(41.0, 9, c_new)
        state = oil.reconcile_state(state, st2)
        self.assertTrue(oil.should_alert(state, st2))

    def test_ok_never_alerts(self):
        c = _cfg()
        state = {"oil_date": "2026-05-15", "alerted_tier": None}
        st = oil.assess(10.0, 2, c)            # OK
        self.assertFalse(oil.should_alert(state, st))

    def test_force_overrides(self):
        c = _cfg()
        state = {"oil_date": "2026-05-15", "alerted_tier": "DUE_SOON"}
        st = oil.assess(43.0, 9, c)            # still DUE_SOON
        self.assertFalse(oil.should_alert(state, st))
        self.assertTrue(oil.should_alert(state, st, force=True))


if __name__ == "__main__":
    unittest.main()
