


from pathlib import Path
import tempfile
import unittest

from onchain_accounting.accounting import build_report
from onchain_accounting.database import connect, init_db
from onchain_accounting.ingestion import import_csv
from onchain_accounting.reconciliation import reconcile

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "data" / "demo"


class DemoPipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test.db"
        init_db(self.db_path)
        self.conn = connect(self.db_path)
        for kind, filename in (
            ("settlements", "settlements.csv"),
            ("indexed_trades", "indexed_trades.csv"),
            ("onchain_trades", "onchain_trades.csv"),
            ("prices", "token_prices.csv"),
        ):
            import_csv(self.conn, kind, DEMO / filename)

    def tearDown(self):
        self.conn.close()
        self.temp_dir.cleanup()

    def test_imports_are_idempotent(self):
        import_csv(self.conn, "settlements", DEMO / "settlements.csv")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM settlements").fetchone()[0], 3)

    def test_import_rejects_non_mainnet_chain_id(self):
        invalid_csv = Path(self.temp_dir.name) / "other-chain.csv"
        invalid_csv.write_text(
            "tx_hash,chain_id,block_number,block_timestamp,executor_address,status,gas_used,effective_gas_price_wei\n"
            "0xdddd,10,1,2026-12-20T00:00:00Z,0x1111,success,21000,1000000000\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "Ethereum mainnet only"):
            import_csv(self.conn, "settlements", invalid_csv)

    def test_reconciliation_classifies_all_expected_cases(self):
        counts = reconcile(self.conn)
        self.assertEqual(counts["MATCHED"], 2)
        self.assertEqual(counts["MISMATCH"], 1)
        self.assertEqual(counts["SETTLEMENT_FAILED"], 1)
        self.assertEqual(counts["MISSING_ONCHAIN_TRADE"], 1)
        self.assertEqual(counts["MISSING_INDEXED_TRADE"], 1)

    def test_reconciliation_flags_trade_without_settlement(self):
        tx_hash = "0x" + "e" * 64
        token_a = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
        token_b = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
        self.conn.execute(
            """INSERT INTO indexed_trades
               (tx_hash, trade_id, sell_token, buy_token, sell_amount_raw, buy_amount_raw,
                sell_decimals, buy_decimals, fee_token, fee_amount_raw)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (tx_hash, "trade-orphan-001", token_a, token_b, "100", "200", 18, 6, None, "0"),
        )
        self.conn.execute(
            """INSERT INTO onchain_trade_events
               (tx_hash, trade_id, sell_token, buy_token, sell_amount_raw, buy_amount_raw,
                fee_token, fee_amount_raw)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (tx_hash, "trade-orphan-001", token_a, token_b, "100", "200", None, "0"),
        )
        self.conn.commit()
        counts = reconcile(self.conn)
        self.assertEqual(counts["MISSING_SETTLEMENT"], 1)

    def test_report_uses_sell_side_once_and_counts_gas_per_transaction(self):
        reconcile(self.conn)
        report = build_report(self.conn)
        self.assertEqual(report["settled_volume_usd"], "4500.00")
        self.assertEqual(report["recorded_protocol_fees_usd"], "4.00")
        self.assertEqual(report["gas_spent_eth"], "0.00914500")
        self.assertEqual(report["matched_trades"], 2)

    def test_unreconciled_trades_are_not_included_in_volume(self):
        reconcile(self.conn)
        report = build_report(self.conn)
        self.assertEqual(report["reconciliation"]["MISMATCH"], 1)
        self.assertEqual(report["settled_volume_usd"], "4500.00")


if __name__ == "__main__":
    unittest.main()