import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import numpy as np
import pandas as pd

from modules.anomaly import events, market, observation, routes


def fixture(size=12):
    days = pd.bdate_range("2025-01-01", periods=121).strftime("%Y%m%d").tolist()
    codes = [f"{i:06d}.SZ" for i in range(size)]
    info = pd.DataFrame(dict(ts_code=codes, industry=["电子"] * size, name=["测试证券" + str(i) for i in range(size)]))
    changes = np.random.default_rng(12).uniform(-1.4, 1.4, (121, size))
    changes[-1] = 0
    close = np.cumprod(1 + changes / 100, axis=0) * 10
    before = close / (1 + changes / 100)
    return days, info, pd.DataFrame(dict(
        ts_code=np.tile(codes, 121), trade_date=np.repeat(days, size),
        close=close.ravel(), open=before.ravel(), pre_close=before.ravel(),
        pct_chg=changes.ravel(), high=np.maximum(close, before).ravel() * 1.005,
        low=np.minimum(close, before).ravel() * .995, amount=100000.0))


class EventsTest(unittest.TestCase):
    def test_rotated_token_retries_only_rejected_environment_credential(self):
        with patch.dict("os.environ", {"TUSHARE_TOKEN": "expired"}), \
                patch("tushare_config._token_from_file", return_value="rotated"), \
                patch("modules.anomaly.market.time.sleep"):
            client = market.Market()
            self.addCleanup(client.session.close)
            with patch.object(client.session, "post") as post:
                post.return_value.json.side_effect = [
                    {"code": 40101},
                    {"code": 0, "data": {"fields": ["is_open"], "items": [[1]]}},
                    {"code": 40101},
                ]
                client.query("trade_cal", ["is_open"])
                self.assertEqual([c.kwargs["json"]["token"] for c in post.call_args_list],
                                 ["expired", "rotated"])
                with self.assertRaises(market.ScanError):
                    client.query("trade_cal", ["is_open"])
                self.assertEqual(post.call_count, 3)

    def setUp(self):
        self.days, self.info, self.df = fixture()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = patch.object(observation, "ROOT", Path(tmp.name))
        root.start()
        self.addCleanup(root.stop)

    def test_peer_even_odd_and_small(self):
        for n in [1, 5, 6, 7, 10]:
            df = pd.DataFrame(dict(trade_date=["today"]*n, industry=["A"]*n, pct_chg=range(n)))
            peer = events.peer_median(df)
            for i in range(n):
                if n <= 5:
                    self.assertTrue(np.isnan(peer[i]))
                else:
                    self.assertEqual(peer[i], df.pct_chg.drop(i).median())

    def test_quiet_day_then_activity_without_price_move(self):
        self.assertEqual(events.detect(self.df, self.days, self.info)["stocks"], [])
        self.df.loc[self.df.index[-1], "amount"] *= 4
        item = events.detect(self.df, self.days, self.info)["stocks"][0]
        self.assertEqual(item["tags"], ["异常放量", "放量滞涨"])
        self.assertEqual(item["amount_ratio"], 4)
        self.assertIsNone(item["metrics"]["amount"]["z"])
        self.assertEqual(item["metrics"]["amount"]["n"], 120)

    def test_whole_sector_and_single_move(self):
        self.df.loc[self.df.index[-1], "pct_chg"] = 9
        result = events.detect(self.df, self.days, self.info)
        self.assertEqual(result["sectors"], [])
        self.assertIn("独立走强", result["stocks"][0]["tags"])
        self.df.loc[self.df.index[-12:], "pct_chg"] = 6
        result = events.detect(self.df, self.days, self.info)
        self.assertEqual(result["sectors"][0]["aligned"], 12)
        self.assertTrue(all("独立走强" not in s["tags"] for s in result["stocks"]))

    def test_no_industry_or_short_history(self):
        self.info["industry"] = None
        df = self.df.iloc[12*22:]
        self.assertEqual(events.detect(df, self.days, self.info)["valid"], 0)
        self.assertEqual(events.detect(self.df, self.days, self.info)["comparable"], 0)

    def test_partial_and_duplicate_pages(self):
        client = market.Market.__new__(market.Market)
        client.query = Mock(side_effect=[self.info.iloc[:6], self.info.iloc[:1]])
        with patch.object(market, "PAGE", 6):
            with self.assertRaises(market.ScanError):
                client.pages("stock_basic", ["ts_code"])
        with self.assertRaises(market.ScanError):
            market.validate_day(self.df.tail(5), self.days[-1], 10)

    def test_archive_empty_latest_and_study(self):
        self.df.loc[self.df.index[-1], "amount"] *= 3
        snapshot = events.detect(self.df, self.days, self.info)
        snapshot["date"] = observation.iso(self.days[-6])
        observation.publish(snapshot)
        self.df.loc[self.df.index[-1], "amount"] /= 3
        record = events.detect(self.df, self.days, self.info, study=observation.study)
        record["date"] = observation.iso(self.days[-1])
        observation.publish(record)
        self.assertEqual([p["days"] for p in record["study"][0]["periods"]], [1, 5])
        self.assertEqual(routes.get_anomalies_by_date("latest")["stocks"], [])
        json.dumps(record, allow_nan=False)

    def test_failure_does_not_publish(self):
        client = Mock()
        client.calendar.return_value = self.days
        client.history.side_effect = market.ScanError("offline")
        with self.assertRaises(market.ScanError):
            observation._scan(client=client)
        self.assertEqual(observation.dates(), [])


    def test_calendar_cutoff_and_non_trading_day(self):
        from datetime import datetime, timedelta
        client = market.Market.__new__(market.Market)

        def calendar(api, fields, **params):
            days = pd.date_range(params["start_date"], params["end_date"])
            return pd.DataFrame(dict(cal_date=days.strftime("%Y%m%d"), is_open=(days.weekday < 5).astype(int)))

        client.query = calendar
        with patch.object(market, "datetime", wraps=datetime) as clock:
            now = datetime(2026, 12, 14, 16, 9, tzinfo=market.SHANGHAI)
            clock.now.return_value = now
            self.assertEqual(client.calendar()[-1], "20261211")
            with self.assertRaises(market.ScanError):
                client.calendar("2026-12-14")
            with self.assertRaises(market.ScanError):
                client.calendar("2026-12-13")
            clock.now.return_value = now + timedelta(minutes=1)
            self.assertEqual(client.calendar()[-1], "20261214")

    def test_day_cache_reuse_and_recovery(self):
        client = market.Market.__new__(market.Market)
        client.pages = Mock(return_value=self.df.tail(12))
        day = self.days[-1]
        with patch.object(market, "CACHE", observation.ROOT):
            client.day(day, 10)
            self.assertEqual(len(client.day(day, 10)), 12)
            self.assertEqual(client.pages.call_count, 1)
            (market.CACHE / (day + ".csv")).write_text("broken", encoding="utf8")
            client.day(day, 10)
            self.assertEqual(client.pages.call_count, 2)
            client.day(day, 10, fresh=True)
            self.assertEqual(client.pages.call_count, 3)

    def test_scan_roundtrip_and_failed_rescan(self):
        client = Mock()
        client.calendar.return_value = self.days
        client.history.return_value = self.df, self.info
        last = self.df.index[-1]
        self.df.loc[last, "amount"] *= 3
        self.df.loc[last, ["high", "close"]] = 20
        result = observation._scan(client=client)
        record = routes.get_anomalies_by_date(result["date"])
        self.assertIn("放量突破", record["stocks"][0]["tags"])
        self.assertEqual(record["version"], 2)
        client.history.side_effect = market.ScanError("not available")
        with self.assertRaises(market.ScanError):
            observation._scan(client=client)
        self.assertEqual(observation.read(result["date"]), record)

    def test_split_does_not_create_false_breakdown(self):
        i = self.df.index[-1]
        price = self.df.loc[i, "pre_close"] / 2
        self.df.loc[i, ["open", "high", "low", "close", "pre_close"]] = price
        self.df.loc[i, "amount"] *= 3
        row = events.detect(self.df, self.days, self.info)["stocks"][0]
        self.assertAlmostEqual(row["bars"][-2][4], price, places=3)
        self.assertNotIn("放量跌破", row["tags"])

    def test_scheduled_scan_skips_existing_day(self):
        from datetime import datetime
        client = Mock()
        client.calendar.return_value = self.days
        client.history.return_value = self.df, self.info
        observation._scan(client=client)
        with patch.object(observation, "datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime(2025, 6, 18, 16, 20, tzinfo=market.SHANGHAI)
            observation._scan(scheduled=True, client=client)
        self.assertEqual(client.history.call_count, 1)
