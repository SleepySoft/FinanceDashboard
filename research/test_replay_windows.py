"""Purpose-built offline tests for the standalone replay."""
from datetime import date, timedelta
import unittest

from replay_windows import replay, _peer_median


def fixture(n=150):
    dates = [(date(2025, 1, 1) + timedelta(days=i)).isoformat() for i in range(n)]
    prices = {d: {"A": ((i*17 % 31)-15)/50} for i, d in enumerate(dates)}
    return dates, prices


class StandaloneReplayTests(unittest.TestCase):
    def test_excluding_self_median_for_odd_even_peer_counts(self):
        for moves in ((-8, -1, 3, 4), (-8, -1, 3, 4, 23)):
            from statistics import median
            group = [(move, str(i)) for i, move in enumerate(moves)]
            for i in range(len(moves)):
                self.assertEqual(_peer_median(group, i), median(moves[:i]+moves[i+1:]))

    def test_strict_overlap_and_shared_start(self):
        dates, prices = fixture(121)
        report = replay(dates, prices)
        self.assertEqual(report["common_eligible"]["dates"], dates[-3:])
        self.assertEqual(report["mode"], "price_only_no_industry_map")
        self.assertEqual(report["windows"][10]["eligible"], 3)

    def test_sustained_compounds_and_future_does_not_change_past(self):
        dates, prices = fixture()
        for d in dates[128:139]:
            prices[d]["A"] = 2.0
        test_date = dates[137]
        before = replay(dates, prices, start=test_date, end=test_date)
        signal = next(s for s in before["signals"] if s["window"] == 10)
        self.assertAlmostEqual(signal["stock_pct"], 100*(1.02**10-1))
        self.assertEqual(signal["direction_days"], 10)
        self.assertEqual(signal["reference_count"], 111)
        self.assertIsNone(signal["peer_pct"])
        for d in dates[138:]:
            prices[d]["A"] = -40
        self.assertEqual(replay(dates, prices, start=test_date, end=test_date), before)

    def test_single_shock_not_mislabeled_as_sustained(self):
        dates, prices = fixture()
        for d in dates[130:140]:
            prices[d]["A"] = 0.1
        prices[dates[139]]["A"] = 10
        report = replay(dates, prices, start=dates[139], end=dates[139])
        self.assertEqual([s["window"] for s in report["signals"]], [1])
        self.assertEqual(report["windows"][5]["concentration_rejected"], 1)
        self.assertEqual(report["windows"][10]["concentration_rejected"], 1)

    def test_equal_endpoint_impulse_vs_gradual_five_days(self):
        dates, gradual = fixture()
        for d in dates[-10:]:
            gradual[d]["A"] = 0.
        for d in dates[-5:]:
            gradual[d]["A"] = 1.
        impulse = {d: dict(row) for d, row in gradual.items()}
        for d in dates[-5:]:
            impulse[d]["A"] = 0.
        impulse[dates[-1]]["A"] = 100*(1.01**5 - 1)
        self.assertEqual([s["window"] for s in replay(dates, gradual, start=dates[-1])["signals"]], [5])
        self.assertEqual([s["window"] for s in replay(dates, impulse, start=dates[-1])["signals"]], [1])

    def test_low_daily_drift_can_require_ten_days(self):
        dates, prices = fixture()
        for d in dates[-10:]:
            prices[d]["A"] = .22
        self.assertEqual([s["window"] for s in replay(dates, prices, start=dates[-1])["signals"]], [10])

    def test_point_in_time_peer_compounding_and_missing(self):
        dates, prices = fixture()
        sectors = {d: {"A":"business", "B":"business", "C":"business", "Z":"other"} for d in dates}
        for d in dates:
            prices[d].update(B=0.5, C=1.5, Z=30)
        for d in dates[-5:]:
            prices[d]["A"] = 4
        report = replay(dates, prices, sectors, windows=(5,), min_peers=2, start=dates[-1])
        signal = next(s for s in report["signals"] if s["symbol"] == "A")
        self.assertAlmostEqual(signal["peer_pct"], 100*(1.01**5-1))
        self.assertAlmostEqual(signal["excess_pp"], 100*(1.04**5-1.01**5))
        del sectors[dates[-2]]["C"]
        self.assertEqual(replay(dates, prices, sectors, windows=(5,), min_peers=2, start=dates[-1])["signals"], [])

    def test_dedup_signals_and_first_detection_delay(self):
        dates, prices = fixture()
        for d in dates[128:145]:
            prices[d]["A"] = 2.
        report = replay(dates, prices, min_excess=1.)
        self.assertGreater(report["windows"][5]["signals"], report["windows"][5]["episodes"])
        comparable = [cluster for cluster in report["first_comparison"] if set(cluster["first"]) == {1,5,10}]
        self.assertTrue(comparable)
        self.assertGreaterEqual(comparable[0]["delay_vs_one"][10], 0)


if __name__ == "__main__":
    unittest.main()
