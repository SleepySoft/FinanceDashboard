import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd

from modules.backtest import records, service
from modules.backtest.models import BacktestRunReq


class _Registry:
    def get(self, strategy_id):
        return object if strategy_id == "demo" else None


class BacktestServiceTests(unittest.TestCase):
    def test_strategy_run_preserves_summary_cache_and_record_shape(self):
        req = BacktestRunReq(
            strategy_id="demo",
            codes=["000001.SZ"],
            start_date="2026-01-01",
            end_date="2026-03-01",
            use_cache=True,
        )
        data_source = MagicMock()
        data_source.get_daily_bars.return_value = pd.DataFrame(
            {"close": range(40)}, index=pd.date_range("2026-01-01", periods=40)
        )
        engine = MagicMock()
        engine.run.return_value = {
            "metrics": {"total_return": 0.125},
            "trades": [{"pnl": 10}, {"pnl": -5}],
            "equity_curve": [
                {"date": "2026-01-01", "value": 100000},
                {"date": "2026-01-02", "value": 100100},
            ],
        }

        with (
            patch.object(service, "get_registry", return_value=_Registry()),
            patch.object(service, "get_data_source", return_value=data_source),
            patch.object(service, "BacktestEngine", return_value=engine),
            patch.object(service.cache, "get", return_value=None),
            patch.object(service.cache, "set") as cache_set,
            patch.object(service.records, "save_record") as save_record,
        ):
            result = service.run_backtest(req)

        self.assertEqual(result["status"], "success")
        self.assertFalse(result["from_cache"])
        self.assertEqual(result["summary"]["total_return"], 0.125)
        self.assertEqual(result["summary"]["total_trades"], 2)
        self.assertEqual(result["summary"]["win_rate"], 0.5)
        self.assertEqual(result["summary"]["profit_factor"], 2.0)
        cache_set.assert_called_once()
        saved = save_record.call_args.args[0]
        self.assertEqual(saved["id"], result["id"])
        self.assertEqual(saved["strategy_id"], "demo")

    def test_cache_hit_keeps_existing_response_contract_without_new_record(self):
        req = BacktestRunReq(
            strategy_id="demo",
            codes=["000001.SZ"],
            start_date="2026-01-01",
            end_date="2026-03-01",
            use_cache=True,
        )
        cached = {
            "id": "bt_old",
            "status": "success",
            "from_cache": False,
            "summary": {"total_return": 0.2},
            "trades": [],
        }
        with (
            patch.object(service, "get_registry", return_value=_Registry()),
            patch.object(service.cache, "get", return_value=cached),
            patch.object(service.records, "save_record") as save_record,
        ):
            result = service.run_backtest(req)

        self.assertTrue(result["from_cache"])
        self.assertNotEqual(result["id"], "bt_old")
        self.assertEqual(result["summary"], cached["summary"])
        save_record.assert_not_called()

    def test_factor_run_only_returns_completed_trades(self):
        runner = MagicMock()
        runner.run.side_effect = [
            {
                "metrics": {"total_return": 0.1},
                "trades": [{"exit_date": "2026-02-01", "pnl": 20}, {"pnl": 99}],
                "equity_curve": [{"date": "2026-01-01", "value": 100}],
            },
            {
                "metrics": {"total_return": 0.3},
                "trades": [{"exit_date": "2026-02-02", "pnl": -10}],
                "equity_curve": [{"date": "2026-01-01", "value": 120}],
            },
        ]
        request = {
            "codes": ["000001.SZ", "000002.SZ"],
            "buy_conditions": [
                {"factor_id": "rsi", "params": {"period": 14}, "operator": "<", "value": 30}
            ],
        }
        with (
            patch.object(service, "get_data_source"),
            patch.object(service, "FactorEngine"),
            patch.object(service, "FactorBacktestRunner", return_value=runner),
        ):
            result = service.run_factor_backtest(request)

        self.assertEqual(result["summary"]["total_return"], 0.2)
        self.assertEqual(result["summary"]["total_trades"], 2)
        self.assertEqual(result["summary"]["win_rate"], 0.5)
        self.assertEqual(result["summary"]["profit_factor"], 2.0)
        self.assertEqual(len(result["trades"]), 2)
        self.assertEqual(result["equity_curve"][0]["value"], 110)


class BacktestRecordTests(unittest.TestCase):
    def test_records_are_sorted_limited_and_deletable(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "records.json"
            path.write_text(
                json.dumps(
                    [
                        {"id": "old", "created_at": "2026-01-01T00:00:00+00:00"},
                        {"id": "new", "created_at": "2026-02-01T00:00:00+00:00"},
                    ]
                ),
                encoding="utf-8",
            )
            with patch.object(records, "RECORDS_FILE", str(path)):
                result = records.list_records(limit=1)
                self.assertEqual(result["count"], 2)
                self.assertEqual(result["records"][0]["id"], "new")
                self.assertEqual(records.get_record("old")["id"], "old")
                records.delete_record("old")
                self.assertEqual(records.list_records()["count"], 1)


if __name__ == "__main__":
    unittest.main()
