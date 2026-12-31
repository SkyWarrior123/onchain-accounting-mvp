
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS settlements (
    tx_hash TEXT PRIMARY KEY,
    chain_id INTEGER NOT NULL,
    block_number INTEGER NOT NULL,
    block_timestamp TEXT NOT NULL,
    executor_address TEXT,
    status TEXT NOT NULL
        CHECK (status IN ('success', 'failed', 'unknown')),
    gas_used TEXT NOT NULL,
    effective_gas_price_wei TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS indexed_trades (
    tx_hash TEXT NOT NULL,
    trade_id TEXT NOT NULL,
    sell_token TEXT NOT NULL,
    buy_token TEXT NOT NULL,
    sell_amount_raw TEXT NOT NULL,
    buy_amount_raw TEXT NOT NULL,
    sell_decimals INTEGER NOT NULL,
    buy_decimals INTEGER NOT NULL,
    fee_token TEXT,
    fee_amount_raw TEXT NOT NULL DEFAULT '0',
    PRIMARY KEY (tx_hash, trade_id)
);

CREATE TABLE IF NOT EXISTS onchain_trade_events (
    tx_hash TEXT NOT NULL,
    trade_id TEXT NOT NULL,
    sell_token TEXT NOT NULL,
    buy_token TEXT NOT NULL,
    sell_amount_raw TEXT NOT NULL,
    buy_amount_raw TEXT NOT NULL,
    fee_token TEXT,
    fee_amount_raw TEXT NOT NULL DEFAULT '0',
    PRIMARY KEY (tx_hash, trade_id)
);

CREATE TABLE IF NOT EXISTS token_prices (
    token_address TEXT PRIMARY KEY,
    symbol TEXT NOT NULL,
    price_usd TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    source TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reconciliation_results (
    tx_hash TEXT NOT NULL,
    trade_id TEXT NOT NULL,
    status TEXT NOT NULL,
    details_json TEXT NOT NULL,
    checked_at TEXT NOT NULL,
    PRIMARY KEY (tx_hash, trade_id)
);

CREATE INDEX IF NOT EXISTS idx_settlements_block
    ON settlements(block_number);

CREATE INDEX IF NOT EXISTS idx_indexed_trades_order
    ON indexed_trades(trade_id);

CREATE INDEX IF NOT EXISTS idx_reconciliation_status
    ON reconciliation_results(status);
"""


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Create and return a SQLite connection."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    return conn


@contextmanager
def session(db_path: str | Path) -> Iterator[sqlite3.Connection]:
    """Manage a database connection with automatic commit/rollback."""
    conn = connect(db_path)

    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db(db_path: str | Path) -> None:
    """Initialize the database schema."""
    with session(db_path) as conn:
        conn.executescript(SCHEMA)
