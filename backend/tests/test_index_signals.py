import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd

from modules.index_signals import core


def make_frame(days=300):
    close = np.linspace(3000, 3300, days)
    return pd.DataFrame({
        "time": pd.date_range("2025-01-01", periods=days, freq="B"),
        "open": close - 2,
        "close": close,
        "low": close - 10,
        "high": close + 10,
        "volume": np.full(days, 1_000_000.0),
    })


class IndexSignalsTests(unittest.TestCase):
    def test_scheduler_has_state_for_every_registered_task(self):
        import main

        self.assertEqual(set(main.SCHEDULER_TASKS), set(main._scheduler_state))

    def test_eastmoney_fields_map_high_and_low_in_documented_order(self):
        payload = {"data": {"klines": ["2026-10-13,10,11,12,9,1000"]}}
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(payload).encode("utf-8")

        with patch.object(core.urllib.request, "urlopen", return_value=response):
            frame = core.fetch_index_daily("000001.SH")

        self.assertEqual(frame.iloc[0]["high"], 12)
        self.assertEqual(frame.iloc[0]["low"], 9)

    def test_cache_normalizes_legacy_high_low_and_refreshes_existing_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "cache.json"
            cache_path.write_text(
                json.dumps({"000001.SH": [["2026-10-13", 10, 11, 12, 9, 1000]]}),
                encoding="utf-8",
            )
            fresh = pd.DataFrame([{
                "time": pd.Timestamp("2026-10-13"), "open": 10, "close": 11.5,
                "low": 8.5, "high": 12.5, "volume": 1200,
            }])

            with patch.object(core, "DAILY_CACHE_FILE", str(cache_path)), \
                    patch.object(core, "fetch_index_daily", return_value=fresh):
                frame = core.get_index_frame("000001.SH")

            self.assertEqual(len(frame), 1)
            self.assertEqual(frame.iloc[0]["close"], 11.5)
            self.assertEqual(frame.iloc[0]["low"], 8.5)
            self.assertEqual(frame.iloc[0]["high"], 12.5)

    def test_scan_passes_zero_based_tail_to_detectors(self):
        checked = []

        def detector(frame, code):
            self.assertEqual(list(frame.index), list(range(len(frame))))
            checked.append(code)
            return []

        captured = {}
        bars = make_frame()
        observed_at = bars["time"].iloc[-1].to_pydatetime().replace(hour=17, tzinfo=core.CHINA)
        with patch.object(core, "_china_now", return_value=observed_at), \
                patch.object(core, "INDICES", {"000001.SH": {"name": "上证指数"}}), \
                patch.object(core, "DETECTORS", [("test_detector", detector)]), \
                patch.object(core, "get_index_frame", return_value=bars), \
                patch.object(core, "load_signals_data", return_value={"signals": []}), \
                patch.object(core, "save_signals_data", side_effect=lambda data: captured.update(data)):
            result = core.run_scan()

        self.assertTrue(result["ok"])
        self.assertEqual(checked, ["000001.SH"])
        self.assertEqual(result["errors"], [])
        self.assertIn("indices", captured)

    def test_empty_cache_after_fetch_failure_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "cache.json"
            cache_path.write_text("{}", encoding="utf-8")
            with patch.object(core, "DAILY_CACHE_FILE", str(cache_path)), \
                    patch.object(core, "fetch_index_daily", side_effect=OSError("offline")):
                with self.assertRaisesRegex(RuntimeError, "无可用缓存数据"):
                    core.get_index_frame("000001.SH")


if __name__ == "__main__":
    unittest.main()
