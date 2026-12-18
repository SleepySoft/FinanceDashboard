"""Offline regressions for index state, evidence cohorts, and scan lifecycle."""
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd

from modules.index_signals import core, routes


CODES = tuple(core.INDICES)
CODE = CODES[0]
DAY = "2026-12-18"
AFTER_CLOSE = datetime(2026, 12, 18, 17, 30, tzinfo=timezone(timedelta(hours=8)))
BEFORE_CLOSE = datetime(2026, 12, 18, 6, 30, tzinfo=timezone.utc)
NEXT_UTC_DATE_NOT_CHINA = datetime(2026, 12, 17, 18, 0, tzinfo=timezone.utc)


def frame(end=DAY, count=100, start=100, finish=119):
    closes = np.linspace(start, finish, count)
    return pd.DataFrame({
        "time": pd.bdate_range(end=end, periods=count),
        "open": closes - 0.1, "high": closes + 1, "low": closes - 1,
        "close": closes, "volume": np.full(count, 1000),
    })


def signal(day=DAY, *, code=CODE, source="backtest", direction="bearish",
           side="below", slope="down", long_side="below", outcome=None):
    return {"code": code, "detector": "shrinking_rally", "date": day,
            "direction": direction, "source": source, "price_at_signal": 100.0,
            "created_at": "2026-12-18T09:30:00+00:00",
            "regime": {"close_vs_ma60": side, "ma60_slope": slope, "close_vs_ma250": long_side},
            "outcome": outcome or {}}


def cache_rows(value, *, day=DAY):
    return [[day, value, value, value - 1, value + 1, 1000]]


class IndexSignalsRedesignTests(unittest.TestCase):
    def test_strict_refresh_does_not_reuse_seed_cache_on_provider_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "cache.json")
            original = json.dumps({CODE: cache_rows(140)})
            path.write_text(original, encoding="utf-8")
            with patch.object(core, "DAILY_CACHE_FILE", str(path)), \
                    patch.object(core, "fetch_index_daily", side_effect=OSError("offline")):
                with self.assertRaises(Exception):
                    core.get_index_frame(CODE, require_fresh=True, as_of=AFTER_CLOSE)
            self.assertEqual(path.read_text(encoding="utf-8"), original)

    def test_china_midnight_and_unfinalized_current_session_are_excluded(self):
        # 18:00 UTC on Dec 17 is already Dec 18 in China, so the synthetic
        # Dec 18 value is not verified closing evidence despite the UTC date.
        for timestamp in (NEXT_UTC_DATE_NOT_CHINA, BEFORE_CLOSE):
            with self.subTest(timestamp=timestamp), tempfile.TemporaryDirectory() as temp:
                path = Path(temp, "cache.json")
                path.write_text(json.dumps({CODE: cache_rows(888)}), encoding="utf-8")
                with patch.object(core, "DAILY_CACHE_FILE", str(path)), \
                        patch.object(core, "fetch_index_daily", return_value=frame()):
                    strict = core.get_index_frame(CODE, require_fresh=True, as_of=timestamp)
                self.assertEqual(str(strict["time"].iloc[-1].date()), "2026-12-17")
                self.assertNotIn(888, strict["close"].to_list())

    def test_before_cutoff_scans_missing_previous_session_but_never_settles_with_today(self):
        prior = "2026-12-17"
        pair = {c: core.INDICES[c] for c in CODES[:2]}
        prices = frame()
        old = signal(str(prices["time"].iloc[-7].date()))
        not_due = signal(str(prices["time"].iloc[-6].date()))
        data = {"signals": [old, not_due]}

        def discover(index_frame, code):
            self.assertEqual(str(index_frame["time"].iloc[-1].date()), prior)
            return [signal(prior, code=code), signal(DAY, code=code)]

        with patch.object(core, "INDICES", pair), \
                patch.object(core, "_china_now", return_value=BEFORE_CLOSE.astimezone(core.CHINA)), \
                patch.object(core, "fetch_index_daily", return_value=prices) as fetch, \
                patch.object(core, "load_signals_data", return_value=data), \
                patch.object(core, "save_signals_data") as save, \
                patch.object(core, "DETECTORS", [("shrinking_rally", discover)]):
            result = routes.scan_now()
            self.assertTrue(result["ok"])
            self.assertEqual((result["status"], result["expected_date"]), ("success", prior))
            self.assertEqual(result["new_signals"], 2)
            self.assertIsNotNone(old["outcome"].get("fwd5"))
            self.assertIsNone(not_due["outcome"].get("fwd5"))
            view = routes.get_signals()
            self.assertEqual(view["market"]["date"], prior)
            self.assertEqual({s["source"] for s in view["latest_signals"]}, {"retrospective"})
            self.assertNotIn(DAY, [s["date"] for s in view["signals"]])

            repeat = routes.scan_now()
            self.assertEqual(repeat["status"], "up_to_date")
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(save.call_count, 1)
            self.assertEqual(data["scan_summary"]["status"], "success")

            data["scan_summary"]["detectors_complete"] = False
            retry = routes.scan_now()
            self.assertEqual(retry["status"], "success")
            self.assertEqual(fetch.call_count, 4)

    def test_monday_before_cutoff_targets_friday(self):
        monday = datetime(2026, 12, 21, 15, 59, tzinfo=core.CHINA)
        self.assertEqual(core._expected_date(monday), "2026-12-18")
        self.assertEqual(core._expected_date(monday.replace(hour=16, minute=10)), "2026-12-21")

    def test_final_refresh_can_settle_horizon_using_final_not_provisional_close(self):
        prices = frame(count=22, start=100, finish=119)
        trigger_day = str(prices["time"].iloc[-6].date())
        signal_record = signal(trigger_day)
        data = {"signals": [signal_record]}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "cache.json")
            path.write_text(json.dumps({CODE: cache_rows(50)}), encoding="utf-8")
            with patch.object(core, "DAILY_CACHE_FILE", str(path)), \
                    patch.object(core, "fetch_index_daily", return_value=prices):
                partial = core.get_index_frame(CODE, require_fresh=True, as_of=BEFORE_CLOSE)
                core.settle_pending(data, {CODE: partial})
                self.assertIsNone(signal_record["outcome"].get("fwd5"))
                final = core.get_index_frame(CODE, require_fresh=True, as_of=AFTER_CLOSE)
                core.settle_pending(data, {CODE: final})
        expected = round((119 / prices["close"].iloc[-6] - 1) * 100, 2)
        self.assertEqual(signal_record["outcome"]["fwd5"], expected)
        self.assertIs(signal_record["outcome"]["hits"]["5"], False)
        self.assertIsNone(signal_record["outcome"].get("fwd10"))

    def test_stats_exact_source_regime_and_per_horizon_denominators(self):
        rows = [
            signal(source="live", outcome={"fwd5": -5.0, "hits": {"5": True}}),
            signal(source="live", outcome={"fwd5": 2.0, "fwd10": -4.0, "hits": {"5": False, "10": True}}),
            signal(source="live", slope="up", outcome={"fwd5": -1.0, "hits": {"5": True}}),
            signal(source="live", long_side="above", outcome={"fwd20": -7.0, "hits": {"20": True}}),
            signal(source="backtest", outcome={"fwd5": -3.0, "hits": {"5": True}}),
        ]
        stats = core.compute_stats({"signals": rows})
        self.assertEqual(len(stats), 4)
        main = next(row for row in stats if row["n"] == 2)
        self.assertEqual(main["source"], "legacy_same_day")
        self.assertEqual((main["ntot5"], main["ntot10"], main["ntot20"]), (2, 1, 0))
        self.assertEqual((main["hit5"], main["hit10"], main["hit20"]), (50, 100, None))
        self.assertEqual((main["avg5"], main["avg10"], main["avg20"]), (-1.5, -4, None))

    def test_scan_consumes_only_aligned_fresh_frame_and_records_provenance(self):
        stale_code = CODES[1]
        stale_frame = frame("2026-12-17")
        fresh_frame = frame()
        seen = []

        def discover(index_frame, code):
            seen.append(code)
            self.assertEqual(list(index_frame.index), list(range(len(index_frame))))
            return [signal(day, code=code, source="live")
                    for day in ("2026-12-17", DAY)]

        saved = Mock()
        with patch.object(core, "INDICES", {c: core.INDICES[c] for c in (CODE, stale_code)}), \
                patch.object(core, "_china_now", return_value=AFTER_CLOSE), \
                patch.object(core, "get_index_frame", side_effect=lambda c, **_: fresh_frame if c == CODE else stale_frame) as fetch, \
                patch.object(core, "load_signals_data", return_value={"signals": []}), \
                patch.object(core, "save_signals_data", saved), \
                patch.object(core, "DETECTORS", [("shrinking_rally", discover)]):
            result = core.run_scan()

        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "partial")
        self.assertEqual(seen, [CODE])
        self.assertTrue(all(c.kwargs.get("require_fresh") for c in fetch.call_args_list))
        final = saved.call_args.args[0]
        cohort = {row["date"]: core.signal_source(row) for row in final["signals"]}
        self.assertEqual(cohort, {DAY: "confirmed_day", "2026-12-17": "retrospective"})

    def test_empty_all_failed_is_unavailable_not_zero_confirmed_signals(self):
        saved = Mock()
        with patch.object(core, "_china_now", return_value=AFTER_CLOSE), \
                patch.object(core, "get_index_frame", side_effect=OSError("offline")), \
                patch.object(core, "load_signals_data", return_value={"signals": [], "indices": {}}), \
                patch.object(core, "save_signals_data", saved), \
                patch.object(core, "settle_pending") as settle:
            result = core.run_scan()
        self.assertFalse(result["ok"])
        self.assertIsNone(result.get("new_signals"))
        settle.assert_not_called()

    def test_event_associations_same_day_and_missing_price_not_counted_as_hits_or_misses(self):
        prices = frame(count=26, start=100, finish=100)
        prices.loc[21:, "close"] = [98, 95, 90, 85, 80]
        trough = str(prices["time"].iloc[-1].date())
        before = str(prices["time"].iloc[-2].date())
        same_day = signal(trough)
        no_price = signal(before)
        no_price["price_at_signal"] = None
        events = core.compute_events({"signals": [same_day, no_price]}, {CODE: prices})
        self.assertTrue(events)
        event = next(e for e in events if e["trough_date"] == trough)
        rows = {row["date"]: row for group in ("warnings", "noise", "concurrent", "associations")
                for row in event.get(group, [])}
        self.assertIn(before, rows)
        self.assertEqual(rows[before].get("verdict"), "unknown")
        self.assertIn(trough, rows)
        self.assertEqual(rows[trough].get("verdict"), "unknown")
        self.assertEqual(rows[trough]["days_before"], 0)

    def test_five_below_is_down_three_each_is_mixed(self):
        def snapshot(above):
            return {code: {"date": DAY, "verified_at": AFTER_CLOSE.isoformat(),
                           "regime": {"close_vs_ma60": "above" if i < above else "below",
                                      "ma60_slope": "down"}}
                    for i, code in enumerate(CODES)}

        market, details = core.market_snapshot(snapshot(1), now=AFTER_CLOSE)
        self.assertEqual((market["above"], market["below"], market["direction"]), (1, 5, "down"))
        self.assertTrue(all(d["freshness"] == "confirmed" for d in details.values()))
        self.assertEqual(core.market_snapshot(snapshot(3), now=AFTER_CLOSE)[0]["direction"], "mixed")
        level = snapshot(3)
        for row in level.values():
            row["regime"] = {"close_vs_ma60": "equal", "ma60_slope": "flat"}
        market, _ = core.market_snapshot(level, now=AFTER_CLOSE)
        self.assertEqual((market["status"], market["direction"], market["equal"], market["slope_flat"]),
                         ("ready", "mixed", 6, 6))
        stale = snapshot(1)
        stale[CODE]["date"] = "2026-12-17"
        market, details = core.market_snapshot(stale, now=AFTER_CLOSE)
        self.assertEqual((market["status"], market["direction"]), ("partial", "unknown"))
        self.assertEqual(details[CODE]["freshness"], "stale")
        self.assertEqual(core.market_snapshot({}, now=AFTER_CLOSE)[0]["status"], "unavailable")

    def test_route_refuses_old_verdict_and_stale_precomputed_signal(self):
        raw = signal()
        data = {"signals": [raw], "indices": {CODE: {"date": "2026-12-17"}},
                "scan_summary": {"latest_signal_keys": [core.signal_key(raw)]},
                "verdicts": [{"detector": raw["detector"], "current_regime": "above", "hit20": 100}]}
        with patch.object(core, "_china_now", return_value=AFTER_CLOSE), \
                patch.object(core, "load_signals_data", return_value=data):
            body = routes.get_signals()
        self.assertEqual(body["market"]["direction"], "unknown")
        self.assertEqual(body["market"]["status"], "unavailable")
        self.assertEqual(body["latest_signals"], [])
        self.assertFalse(body.get("verdicts"))
        self.assertEqual(body["stats"][0]["regime"], "below")
        self.assertEqual(body["stats"][0]["source"], "legacy_backtest")

    def test_settlement_does_not_slide_forward_when_expected_session_missing(self):
        prices = frame(count=22, start=100, finish=119)
        sessions = [str(v.date()) for v in prices["time"]]
        data = {"signals": [signal(sessions[0])]}
        core.settle_pending(data, {CODE: prices.drop(index=3)}, session_dates=sessions)
        self.assertFalse(data["signals"][0]["outcome"].get("settled"))
        self.assertIsNone(data["signals"][0]["outcome"].get("fwd5"))

    def test_all_fresh_fetches_failed_keeps_prior_stale_snapshot_different_from_no_data(self):
        previous_day = "2026-12-17"
        prior = {c: {"date": previous_day, "verified_at": "2026-12-17T17:30:00+08:00",
                     "close": 900, "regime": {"close_vs_ma60": "below", "ma60_slope": "down"}}
                 for c in CODES}
        state = {"signals": [], "indices": prior, "last_scan": "2026-12-17T09:30:00+00:00"}
        save = Mock()
        with patch.object(core, "_china_now", return_value=AFTER_CLOSE), \
                patch.object(core, "get_index_frame", side_effect=OSError("offline")), \
                patch.object(core, "load_signals_data", return_value=state), \
                patch.object(core, "save_signals_data", save), \
                patch.object(core, "settle_pending") as settle:
            result = core.run_scan()
            body = routes.get_signals()
        self.assertFalse(result["ok"])
        self.assertIsNone(result.get("new_signals"))
        settle.assert_not_called()
        self.assertEqual(save.call_args.args[0]["indices"], prior)
        self.assertEqual(body["market"]["direction"], "unknown")
        self.assertEqual(body["indices"][CODE]["close"], 900)
        self.assertEqual(body["indices"][CODE]["freshness"], "stale")
        self.assertFalse(body["latest_signals"])


if __name__ == "__main__":
    unittest.main()
