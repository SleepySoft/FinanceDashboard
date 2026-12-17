import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from modules.holdings import module as holdings


class HoldingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmp.name)
        self.code = "000001.SZ"
        self.data_patcher = patch.object(holdings, "DATA_DIR", str(self.data_dir))
        self.reports_patcher = patch.object(holdings, "REPORTS_DIR", str(self.data_dir))
        self.data_patcher.start()
        self.reports_patcher.start()

        def init_stock(code: str) -> dict:
            (self.data_dir / code).mkdir(parents=True, exist_ok=True)
            return {"code": code}

        holdings.configure(init_stock=init_stock)

    def tearDown(self):
        self.reports_patcher.stop()
        self.data_patcher.stop()
        self.tmp.cleanup()

    def test_bad_summary_does_not_hide_other_stocks(self):
        for code, content in [
            ("bad", '{"summary": null}'),
            ("string", '{"summary": {"avg_cost": "bad"}}'),
            ("ok", '{"summary": {"total_quantity": 10, "avg_cost": 2, "realized_pnl": -4}}'),
        ]:
            folder = self.data_dir / code
            folder.mkdir()
            (folder / "holdings.json").write_text(content, encoding="utf-8")
        self.assertEqual(holdings.list_holdings(), [
            {"code": "ok", "quantity": 10, "avg_cost": 2, "realized_pnl": -4}
        ])

    def test_trade_rebuild_preserves_cross_day_matching(self):
        buy = holdings.TradeIn(
            date="2026-10-10", time="10:00:00", type="buy", price=10, quantity=100
        )
        sell = holdings.TradeIn(
            date="2026-10-11", time="10:00:00", type="sell", price=12, quantity=40
        )

        holdings.add_trade(self.code, buy)
        result = holdings.add_trade(self.code, sell)
        detail = holdings.get_holdings(self.code)

        self.assertEqual(result["summary"]["total_quantity"], 60)
        self.assertEqual(result["summary"]["avg_cost"], 10)
        self.assertEqual(result["summary"]["realized_pnl"], 80)
        self.assertEqual(detail["t_trades"][0]["type"], "正T(跨天)")

    def test_duplicate_trade_is_idempotent(self):
        trade = holdings.TradeIn(
            date="2026-10-10",
            time="10:00:00",
            type="buy",
            price=10,
            quantity=100,
            idempotent_key="fixed-key",
        )

        first = holdings.add_trade(self.code, trade)
        second = holdings.add_trade(self.code, trade)

        self.assertEqual(first["status"], "ok")
        self.assertEqual(second["status"], "skipped")
        self.assertEqual(len(holdings.get_holdings_trades(self.code)["trades"]), 1)


if __name__ == "__main__":
    unittest.main()
