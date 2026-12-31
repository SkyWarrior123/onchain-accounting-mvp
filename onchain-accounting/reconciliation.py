from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

COMPARE_FIELDS = (
    "sell_token", "buy_token", "sell_amount_raw", "buy_amount_raw",
    "fee_token", "fee_amount_raw",
)


def reconcile(conn: sqlite3.Connection) -> dict[str, int]:
    """Compare indexed trade rows with normalized on-chain Trade-event evidence."""
    indexed = {
        (row["tx_hash"], row["trade_id"]): dict(row)
        for row in conn.execute("SELECT * FROM indexed_trades")
    }
    onchain = {
        (row["tx_hash"], row["trade_id"]): dict(row)
        for row in conn.execute("SELECT * FROM onchain_trade_events")
    }
    keys = sorted(set(indexed) | set(onchain))
    checked_at = datetime.now(timezone.utc).isoformat()
    counts: dict[str, int] = {}

    for tx_hash, trade_id in keys:
        left = indexed.get((tx_hash, trade_id))
        right = onchain.get((tx_hash, trade_id))
        settlement = conn.execute(
            "SELECT status FROM settlements WHERE tx_hash = ?", (tx_hash,)
        ).fetchone()
        differences: list[dict[str, str]] = []

        if left is None:
            status = "MISSING_INDEXED_TRADE"
        elif right is None:
            status = "MISSING_ONCHAIN_TRADE"
        elif settlement is None:
            status = "MISSING_SETTLEMENT"
        elif settlement["status"] != "success":
            status = "SETTLEMENT_FAILED" if settlement["status"] == "failed" else "SETTLEMENT_STATUS_UNKNOWN"
        else:
            for field in COMPARE_FIELDS:
                if field.endswith("token"):
                    a = (left.get(field) or "").lower()
                    b = (right.get(field) or "").lower()
                elif field.endswith("amount_raw"):
                    a = str(int(left.get(field) or "0"))
                    b = str(int(right.get(field) or "0"))
                else:
                    a = left.get(field) or ""
                    b = right.get(field) or ""
                if a != b:
                    differences.append({"field": field, "indexed": a, "onchain": b})
            status = "MISMATCH" if differences else "MATCHED"

        details = {
            "has_indexed_trade": left is not None,
            "has_onchain_event": right is not None,
            "settlement_status": settlement["status"] if settlement else None,
            "differences": differences,
        }
        conn.execute(
            """INSERT INTO reconciliation_results
               (tx_hash, trade_id, status, details_json, checked_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(tx_hash, trade_id) DO UPDATE SET
                 status=excluded.status, details_json=excluded.details_json,
                 checked_at=excluded.checked_at""",
            (tx_hash, trade_id, status, json.dumps(details, sort_keys=True), checked_at),
        )
        counts[status] = counts.get(status, 0) + 1

    conn.commit()
    return counts