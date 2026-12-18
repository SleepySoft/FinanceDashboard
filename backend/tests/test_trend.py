import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd

from modules.anomaly import events, observation, routes, trend
from test_anomaly import fixture


def transitions():
    days, info, frame = fixture(11)
    # The fixture values below are additive log percentage points.
    quiet = [.18, -.20] * 5
    profiles = [
        (quiet, [.35, .45, .40]),                  # gentle onset
        (quiet, [1.20, 0, 0]),                     # same net, single jump
        (quiet, [0, 0, 1.20]),                     # same net, latest jump
        ([2, -2] * 5, [.35, .45, .40]),            # prior high noise
        ([.18] * 10, [.35, .45, .40]),             # direction already formed
        (quiet, [-.35, -.45, -.40]),               # mirror
        (quiet, [.60, -.45, 1.05]),                # same net, high path reversal
        ([.18, -.20] * 4 + [7, -7], [.35, .45, .40]),  # earlier shock
        (quiet, [.32, .12, .85]),                  # latest jump dominates
        (quiet, [.015, .035, .012]),               # tiny changes
        (quiet, [3.2, 3.3, 3.4]),                  # evenly distributed hot streak
    ]
    for code, (base, move) in zip(info.ts_code, profiles):
        rows = frame.index[frame.ts_code.eq(code)][-13:]
        frame.loc[rows, "pct_chg"] = 100 * np.expm1(np.asarray(base + move) / 100)
    return days, info, frame


class TrendTest(unittest.TestCase):
    def test_quiet_transition_vs_spikes_noise_and_drift(self):
        days, info, frame = transitions()
        record = events.detect(frame, days, info)
        result = record["trend"]
        self.assertEqual(result["eligible"], 11)
        self.assertEqual(set(row["code"] for row in result["rows"]), {"000000.SZ", "000005.SZ"})
        up, down = (next(r for r in result["rows"] if r["direction"] == d) for d in ("up", "down"))
        self.assertAlmostEqual(up["return3"], 100 * np.expm1(.012), places=4)
        self.assertEqual(up["quiet_end"], days[-4])
        self.assertEqual(up["start"], days[-3])
        self.assertEqual(up["aligned"], 3)
        self.assertEqual(down["aligned"], 3)
        self.assertNotEqual(up["return5"], up["return10"])
        self.assertEqual(up["amount_ratio"], 1)
        self.assertTrue(trend.valid_snapshot(result))
        json.dumps(record, allow_nan=False)

    def test_missing_session_is_not_compressed_and_future_is_ignored(self):
        days, info, frame = transitions()
        original = events.detect(frame, days, info)["trend"]
        future = frame.iloc[[-1]].assign(trade_date="20990101", pct_chg=99)
        self.assertEqual(events.detect(
            pd.concat([frame, future]), days, info)["trend"], original)
        cut = frame.loc[~(frame.ts_code.eq("000000.SZ") & frame.trade_date.eq(days[-2]))]
        cut_result = events.detect(cut, days, info)["trend"]
        self.assertEqual(cut_result["eligible"], 10)
        self.assertNotIn("000000.SZ", [r["code"] for r in cut_result["rows"]])
        short = frame.loc[frame.trade_date.isin(days[-60:])]
        self.assertEqual(events.detect(short, days, info)["trend"]["eligible"], 0)

    def test_amount_and_industry_do_not_gate_onset(self):
        days, info, frame = transitions()
        frame.loc[frame.ts_code.eq("000000.SZ"), "amount"] = 100000
        original = events.detect(frame, days, info)["trend"]["rows"]
        info["industry"] = None
        frame.loc[(frame.ts_code.eq("000000.SZ") & frame.trade_date.isin(days[-3:])), "amount"] *= 20
        result = events.detect(frame, days, info)["trend"]["rows"]
        self.assertEqual([(r["code"], r["score"]) for r in result],
                         [(r["code"], r["score"]) for r in original])
        self.assertEqual(next(r for r in result if r["code"] == "000000.SZ")["amount_ratio"], 20)

    def test_bigger_move_does_not_get_a_higher_rank_for_equal_paths(self):
        days, _, frame = transitions()
        template = frame.loc[frame.ts_code.eq("000000.SZ"), "pct_chg"].to_numpy()
        returns = np.vstack([template, template])
        returns[1, -3:] = 100 * np.expm1(1.20 * np.log1p(returns[0, -3:] / 100))
        result = trend.evaluate(returns, np.ones_like(returns), days, ["small", "big"])
        rows = {row["code"]: row for row in result["rows"]}
        self.assertGreater(rows["big"]["return3"], rows["small"]["return3"])
        self.assertEqual(rows["big"]["score"], rows["small"]["score"])

    def test_snapshot_roundtrip_old_and_corrupt_extension_and_add(self):
        days, info, frame = transitions()
        day = observation.iso(days[-1])
        with TemporaryDirectory() as directory, patch.object(observation, "ROOT", Path(directory)), \
             patch.object(routes, "REPORTS_DIR", directory), patch.object(routes, "_init_stock", Mock()) as init:
            client = Mock()
            client.calendar.return_value = days
            client.history.return_value = frame, info
            result = observation._scan(selected=day, client=client)
            self.assertEqual(result["date"], day)
            self.assertEqual(result["trends_found"], 2)
            record = routes.get_anomalies_by_date(day)
            self.assertTrue(trend.valid_snapshot(record["trend"]))
            self.assertNotIn("000000.SZ", [r["code"] for r in record["stocks"]])
            self.assertEqual(routes.add_anomaly_to_dashboard("000000.SZ", day)["status"], "ok")
            init.assert_called_once_with("000000.SZ", "测试证券0", "电子")
            record["trend"]["rows"][0]["daily"] = []
            observation.publish(record)
            self.assertNotIn("trend", routes.get_anomalies_by_date(day))
            del record["trend"]
            observation.publish(record)
            self.assertEqual(observation.read(day), record)
