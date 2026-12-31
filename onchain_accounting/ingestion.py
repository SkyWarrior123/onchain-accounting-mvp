from __future__ import annotations

import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path
import sqlite3


REQUIRED_COLUMNS = {
    "settlements": {
        "tx_hash", "chain_id", "block_number", "block_timestamp",
        "executor_address", "status", "gas_used", "effective_gas_price_wei",
    },
    "indexed_trades": {
        "tx_hash", "trade_id", "sell_token", "buy_token", "sell_amount_raw",
        "buy_amount_raw", "sell_decimals", "buy_decimals", "fee_token", "fee_amount_raw",
    },
    "onchain_trades": {
        "tx_hash", "trade_id", "sell_token", "buy_token", "sell_amount_raw",
        "buy_amount_raw", "fee_token", "fee_amount_raw",
    },
    "prices": {"token_address", "symbol", "price_usd", "observed_at", "source"},
}


def _required(row: dict[str, str], field: str, line: int) -> str:
    value = (row.get(field) or "").strip()
    if not value:
        raise ValueError(f"CSV line {line}: '{field}' must not be empty")
    return value


def _non_negative_int(value: str, field: str, line: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"CSV line {line}: '{field}' must be an integer") from exc
    if parsed < 0:
        raise ValueError(f"CSV line {line}: '{field}' must be non-negative")
    return parsed


def _decimal_string(value: str, field: str, line: int) -> str:
    try:
        parsed = Decimal(value)
    except (InvalidOperation, TypeError) as exc:
        raise ValueError(f"CSV line {line}: '{field}' must be a decimal number") from exc
    if not parsed.is_finite() or parsed < 0:
        raise ValueError(f"CSV line {line}: '{field}' must be finite and non-negative")
    return format(parsed, "f")


def _address(value: str) -> str:
    # Contract addresses are case-insensitive. This also supports symbolic demo IDs.
    return value.strip().lower()


def _load_rows(path: str | Path, kind: str) -> list[dict[str, str]]:
    if kind not in REQUIRED_COLUMNS:
        raise ValueError(f"Unknown dataset '{kind}'. Choose: {', '.join(REQUIRED_COLUMNS)}")
    with Path(path).open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        columns = set(reader.fieldnames or [])
        missing = REQUIRED_COLUMNS[kind] - columns
        if missing:
            raise ValueError(f"{kind} CSV is missing columns: {', '.join(sorted(missing))}")
        return list(reader)


def import_csv(conn: sqlite3.Connection, kind: str, path: str | Path) -> int:
    """Import a normalized CSV file. Re-imports are safe (primary-key upserts)."""
    rows = _load_rows(path, kind)
    count = 0

    if kind == "settlements":
        sql = """INSERT INTO settlements
            (tx_hash, chain_id, block_number, block_timestamp, executor_address, status, gas_used, effective_gas_price_wei)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(tx_hash) DO UPDATE SET
              chain_id=excluded.chain_id, block_number=excluded.block_number,
              block_timestamp=excluded.block_timestamp, executor_address=excluded.executor_address,
              status=excluded.status, gas_used=excluded.gas_used,
              effective_gas_price_wei=excluded.effective_gas_price_wei"""
        for line, row in enumerate(rows, start=2):
            status = _required(row, "status", line).lower()
            if status not in {"success", "failed", "unknown"}:
                raise ValueError(f"CSV line {line}: status must be success, failed or unknown")
            chain_id = _non_negative_int(_required(row, "chain_id", line), "chain_id", line)
            if chain_id != 1:
                raise ValueError(f"CSV line {line}: this MVP currently supports Ethereum mainnet only (chain_id=1)")
            values = (
                _address(_required(row, "tx_hash", line)),
                chain_id,
                _non_negative_int(_required(row, "block_number", line), "block_number", line),
                _required(row, "block_timestamp", line),
                _address(row.get("executor_address", "")) or None,
                status,
                str(_non_negative_int(_required(row, "gas_used", line), "gas_used", line)),
                str(_non_negative_int(_required(row, "effective_gas_price_wei", line), "effective_gas_price_wei", line)),
            )
            conn.execute(sql, values)
            count += 1

    elif kind in {"indexed_trades", "onchain_trades"}:
        if kind == "indexed_trades":
            sql = """INSERT INTO indexed_trades
                (tx_hash, trade_id, sell_token, buy_token, sell_amount_raw, buy_amount_raw,
                 sell_decimals, buy_decimals, fee_token, fee_amount_raw)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(tx_hash, trade_id) DO UPDATE SET
                  sell_token=excluded.sell_token, buy_token=excluded.buy_token,
                  sell_amount_raw=excluded.sell_amount_raw, buy_amount_raw=excluded.buy_amount_raw,
                  sell_decimals=excluded.sell_decimals, buy_decimals=excluded.buy_decimals,
                  fee_token=excluded.fee_token, fee_amount_raw=excluded.fee_amount_raw"""
        else:
            sql = """INSERT INTO onchain_trade_events
                (tx_hash, trade_id, sell_token, buy_token, sell_amount_raw, buy_amount_raw,
                 fee_token, fee_amount_raw)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(tx_hash, trade_id) DO UPDATE SET
                  sell_token=excluded.sell_token, buy_token=excluded.buy_token,
                  sell_amount_raw=excluded.sell_amount_raw, buy_amount_raw=excluded.buy_amount_raw,
                  fee_token=excluded.fee_token, fee_amount_raw=excluded.fee_amount_raw"""
        for line, row in enumerate(rows, start=2):
            common = (
                _address(_required(row, "tx_hash", line)),
                _required(row, "trade_id", line),
                _address(_required(row, "sell_token", line)),
                _address(_required(row, "buy_token", line)),
                str(_non_negative_int(_required(row, "sell_amount_raw", line), "sell_amount_raw", line)),
                str(_non_negative_int(_required(row, "buy_amount_raw", line), "buy_amount_raw", line)),
            )
            if kind == "indexed_trades":
                sql = sql.replace("fee_token=excluded.fee_token", "sell_decimals=excluded.sell_decimals, buy_decimals=excluded.buy_decimals, fee_token=excluded.fee_token")
                decimals = (
                    _non_negative_int(_required(row, "sell_decimals", line), "sell_decimals", line),
                    _non_negative_int(_required(row, "buy_decimals", line), "buy_decimals", line),
                )
                if decimals[0] > 36 or decimals[1] > 36:
                    raise ValueError(f"CSV line {line}: token decimals must be between 0 and 36")
                fee_token = _address(row.get("fee_token", "")) or None
                fee_amount = str(_non_negative_int(row.get("fee_amount_raw") or "0", "fee_amount_raw", line))
                conn.execute(sql, common + decimals + (fee_token, fee_amount))
            else:
                fee_token = _address(row.get("fee_token", "")) or None
                fee_amount = str(_non_negative_int(row.get("fee_amount_raw") or "0", "fee_amount_raw", line))
                conn.execute(sql, common + (fee_token, fee_amount))
            count += 1

    elif kind == "prices":
        sql = """INSERT INTO token_prices (token_address, symbol, price_usd, observed_at, source)
                 VALUES (?, ?, ?, ?, ?)
                 ON CONFLICT(token_address) DO UPDATE SET
                   symbol=excluded.symbol, price_usd=excluded.price_usd,
                   observed_at=excluded.observed_at, source=excluded.source"""
        for line, row in enumerate(rows, start=2):
            price = _decimal_string(_required(row, "price_usd", line), "price_usd", line)
            if Decimal(price) <= 0:
                raise ValueError(f"CSV line {line}: price_usd must be greater than zero")
            conn.execute(sql, (
                _address(_required(row, "token_address", line)),
                _required(row, "symbol", line), price,
                _required(row, "observed_at", line),
                _required(row, "source", line),
            ))
            count += 1

    conn.commit()
    return count