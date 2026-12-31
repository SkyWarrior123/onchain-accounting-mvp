from __future__ import annotations

from decimal import Decimal, localcontext
import sqlite3

WEI_PER_ETH = Decimal(10) ** 18


def token_amount(raw_amount: str, decimals: int) -> Decimal:
    """Convert an integer base-unit amount into a human-readable token amount."""
    with localcontext() as ctx:
        ctx.prec = 60
        return Decimal(raw_amount) / (Decimal(10) ** int(decimals))


def _price_map(conn: sqlite3.Connection) -> dict[str, dict[str, str]]:
    return {
        row["token_address"]: {"symbol": row["symbol"], "price_usd": row["price_usd"]}
        for row in conn.execute("SELECT token_address, symbol, price_usd FROM token_prices")
    }


def build_report(conn: sqlite3.Connection) -> dict:
    prices = _price_map(conn)
    settlements = list(conn.execute("SELECT * FROM settlements"))
    reconciliation = list(conn.execute("SELECT status, COUNT(*) AS n FROM reconciliation_results GROUP BY status"))
    status_counts = {row["status"]: row["n"] for row in reconciliation}

    matched = conn.execute(
        """SELECT i.*, s.executor_address
           FROM reconciliation_results r
           JOIN indexed_trades i ON i.tx_hash = r.tx_hash AND i.trade_id = r.trade_id
           JOIN settlements s ON s.tx_hash = i.tx_hash
           WHERE r.status = 'MATCHED'"""
    ).fetchall()

    volume_usd = Decimal("0")
    fees_usd = Decimal("0")
    unpriced_volume_trades = 0
    unpriced_fee_trades = 0
    executor_volume: dict[str, Decimal] = {}

    for trade in matched:
        sell_amount = token_amount(trade["sell_amount_raw"], trade["sell_decimals"])
        sell_price = prices.get(trade["sell_token"])
        if sell_price:
            trade_volume = sell_amount * Decimal(sell_price["price_usd"])
            volume_usd += trade_volume
            executor = trade["executor_address"] or "UNKNOWN"
            executor_volume[executor] = executor_volume.get(executor, Decimal("0")) + trade_volume
        else:
            unpriced_volume_trades += 1

        fee_raw = trade["fee_amount_raw"] or "0"
        if int(fee_raw) > 0:
            if not trade["fee_token"]:
                unpriced_fee_trades += 1
                continue
            fee_price = prices.get(trade["fee_token"])
            if fee_price:
                # Fee amounts are represented in the fee token's base units.
                fee_decimals = trade["sell_decimals"] if trade["fee_token"] == trade["sell_token"] else None
                if fee_decimals is None:
                    # For this MVP, fees are expected in either the sell or buy token.
                    fee_decimals = trade["buy_decimals"] if trade["fee_token"] == trade["buy_token"] else None
                if fee_decimals is not None:
                    fees_usd += token_amount(fee_raw, fee_decimals) * Decimal(fee_price["price_usd"])
                else:
                    unpriced_fee_trades += 1
            else:
                unpriced_fee_trades += 1

    gas_eth = Decimal("0")
    for settlement in settlements:
        gas_eth += (Decimal(settlement["gas_used"]) * Decimal(settlement["effective_gas_price_wei"])) / WEI_PER_ETH
    eth_price = prices.get("native:eth")
    gas_usd = gas_eth * Decimal(eth_price["price_usd"]) if eth_price else None

    return {
        "settlement_transactions": len(settlements),
        "successful_settlements": sum(1 for s in settlements if s["status"] == "success"),
        "failed_settlements": sum(1 for s in settlements if s["status"] == "failed"),
        "indexed_trades": conn.execute("SELECT COUNT(*) FROM indexed_trades").fetchone()[0],
        "onchain_trade_events": conn.execute("SELECT COUNT(*) FROM onchain_trade_events").fetchone()[0],
        "reconciliation": status_counts,
        "matched_trades": len(matched),
        "settled_volume_usd": format(volume_usd, ".2f"),
        "recorded_protocol_fees_usd": format(fees_usd, ".2f"),
        "unpriced_volume_trades": unpriced_volume_trades,
        "unpriced_fee_trades": unpriced_fee_trades,
        "gas_spent_eth": format(gas_eth, ".8f"),
        "gas_spent_usd": format(gas_usd, ".2f") if gas_usd is not None else None,
        "executor_volume_usd": {executor: format(value, ".2f") for executor, value in sorted(executor_volume.items())},
        "valuation_note": "USD amounts use the single reference price supplied for each token; this is a demo valuation, not historical market pricing.",
    }