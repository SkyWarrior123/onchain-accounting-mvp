# On-Chain Accounting & Reconciliation MVP

A small, protocol-agnostic portfolio project that demonstrates how to turn normalized blockchain settlement and trade data into reproducible accounting outputs.

The MVP uses **Python's standard library, CSV and SQLite**. It compares two independently sourced trade datasets, classifies discrepancies, and calculates basic trading-volume, fee and transaction-gas metrics.

> **Scope:** This is an educational, local-first MVP. It does not connect to a blockchain node, decode live contract events, call an external indexer, or provide audited financial reporting. The bundled CSV records and prices are synthetic. The current gas-cost calculation and demo fixtures are Ethereum-mainnet-specific (`chain_id=1`, gas denominated in ETH), while the data model is intended as a starting point for other EVM-based settlement systems.

## What it demonstrates

- Import normalized settlement, indexed-trade, on-chain-event and token-price CSV files.
- Store raw integer token amounts without converting them to floating-point numbers.
- Make imports repeatable using primary-key upserts.
- Compare indexed trade records with separately decoded on-chain event records.
- Identify matched, mismatched, missing and failed settlement records.
- Calculate sell-side USD trading volume without counting both sides of a swap twice.
- Calculate recorded fees when fee-token decimals and prices are available.
- Calculate transaction gas once per settlement transaction.
- Generate a repeatable command-line accounting report.

## Architecture

```text
 Normalized CSV exports
 (indexer / API / decoded logs)
             |
     +-------+--------+
     |                |
 Settlement data   Trade data
                     /    \
           Indexed data  On-chain events
                     \    /
                      Python
                    ingestion
                        |
                     SQLite
                        |
               Reconciliation
                        |
              +---------+---------+
              |                   |
        Data-quality results  Accounting report
              |                   |
       Missing / failed /    Volume / fees / gas /
       mismatched / matched  executor-level volume
```

## Repository structure

```text
onchain-accounting-mvp/
├── .github/
│   └── workflows/
│       └── tests.yml
├── data/
│   └── demo/
│       ├── indexed_trades.csv
│       ├── onchain_trades.csv
│       ├── settlements.csv
│       └── token_prices.csv
├── onchain_accounting/
│   ├── __init__.py
│   ├── __main__.py
│   ├── accounting.py
│   ├── cli.py
│   ├── database.py
│   ├── ingestion.py
│   └── reconciliation.py
├── tests/
│   ├── test_accounting.py
│   └── test_pipeline.py
├── .gitignore
├── .python-version
├── LICENSE
├── Makefile
├── README.md
└── pyproject.toml
```

## Requirements

- Python 3.10 or later
- No third-party Python runtime dependencies
- macOS, Linux or Windows

The demo uses Ethereum mainnet-style token addresses and ETH gas accounting. The loader currently rejects other chain IDs so that gas costs from different native currencies cannot accidentally be combined.

## Quick start

Clone or download the repository, then run these commands from its root:

### Virtual Env
From project root:
```bash
python3 -m venv .venv
```

* Activate it:
```bash
source .venv/bin/activate
```

```bash
# Run the complete demo: initialize, import, reconcile and report
python -m onchain_accounting demo

# Run the unit and pipeline tests
python -m unittest discover -s tests -v
```

To print a JSON report:

```bash
python -m onchain_accounting demo --json
```

To run the individual steps:

```bash
# Create the SQLite schema
python -m onchain_accounting init

# Load the included synthetic data
python -m onchain_accounting load-demo

# Reconcile indexed trades against on-chain event records
python -m onchain_accounting reconcile

# Print the accounting report
python -m onchain_accounting report
```

To use a different SQLite database:

```bash
python -m onchain_accounting --db data/test_run.db demo
```

Optionally install the package in editable mode to use the command-line entry point:

```bash
python -m pip install -e .
onchain-accounting demo
```

## Data model and CSV formats

The application accepts four normalized CSV files. Column names are part of the import contract.

### 1. `settlements.csv`

| Column | Description |
|---|---|
| `tx_hash` | Settlement transaction hash |
| `chain_id` | EVM chain ID; currently must be `1` |
| `block_number` | Block containing the transaction |
| `block_timestamp` | ISO-8601 timestamp, preferably UTC |
| `executor_address` | Address attributed to the transaction's executor, if known |
| `status` | `success`, `failed` or `unknown` |
| `gas_used` | Gas consumed by the transaction |
| `effective_gas_price_wei` | Effective gas price in wei |

### 2. `indexed_trades.csv`

| Column | Description |
|---|---|
| `tx_hash` | Settlement transaction hash |
| `trade_id` | Stable trade or fill identifier |
| `sell_token`, `buy_token` | Token contract addresses |
| `sell_amount_raw`, `buy_amount_raw` | Integer token amounts in base units |
| `sell_decimals`, `buy_decimals` | Token decimals, between 0 and 36 |
| `fee_token` | Fee token address; blank if no fee |
| `fee_amount_raw` | Fee amount in fee-token base units; use `0` if absent |

### 3. `onchain_trades.csv`

Uses the same identity, token, amount and fee fields as `indexed_trades.csv`, except that decimal metadata is not repeated. The reconciliation engine compares raw base-unit amounts, not formatted token amounts.

### 4. `token_prices.csv`

| Column | Description |
|---|---|
| `token_address` | Token address; use `native:eth` for ETH gas valuation |
| `symbol` | Display symbol |
| `price_usd` | Positive reference price in USD |
| `observed_at` | Price observation timestamp |
| `source` | Price provider, query or dataset provenance |

Addresses are normalized to lowercase on import. The example uses WETH and USDC contract addresses with synthetic prices.

## Import your own normalized data

The MVP does not fetch blockchain data itself. First export or decode data from a trusted source, normalize it to the CSV formats above, then run:

```bash
python -m onchain_accounting init
python -m onchain_accounting import-csv --kind settlements --file ./exports/settlements.csv
python -m onchain_accounting import-csv --kind indexed_trades --file ./exports/indexed_trades.csv
python -m onchain_accounting import-csv --kind onchain_trades --file ./exports/onchain_trades.csv
python -m onchain_accounting import-csv --kind prices --file ./exports/token_prices.csv
python -m onchain_accounting reconcile
python -m onchain_accounting report
```

Use `--db path/to/file.db` before the subcommand when you need a separate database.

## Reconciliation logic

Each trade is keyed by `(tx_hash, trade_id)`. The engine compares token addresses, raw sell and buy amounts, fee token and fee amount. It also checks whether a corresponding settlement exists and whether it succeeded.

| Classification | Meaning |
|---|---|
| `MATCHED` | Indexed data matches the on-chain event and the settlement succeeded |
| `MISMATCH` | One or more token or amount fields differ |
| `MISSING_ONCHAIN_TRADE` | An indexed trade has no corresponding on-chain event |
| `MISSING_INDEXED_TRADE` | An on-chain event has no corresponding indexed trade |
| `MISSING_SETTLEMENT` | Trade records exist but the settlement transaction is absent |
| `SETTLEMENT_FAILED` | The associated settlement transaction failed |
| `SETTLEMENT_STATUS_UNKNOWN` | A settlement exists but its status is not conclusive |

Only `MATCHED` trades are included in the headline volume and fee calculations. Unmatched records remain visible in the reconciliation output rather than being silently counted as settled activity.

## Accounting conventions

- **Trading volume:** calculated from the sell side only (`sell_amount × sell-token USD price`) to avoid counting both sides of a swap as two separate volumes.
- **Fees:** calculated from the recorded fee amount and fee-token price. In this MVP, the fee token must be either the sell token or buy token so that its decimals are known.
- **Gas:** calculated once per settlement transaction as `gas_used × effective_gas_price_wei`, then converted from wei to ETH.
- **Gas USD valuation:** shown only when the `native:eth` reference price is present.
- **Precision:** raw amounts are retained as integer strings and calculations use Python `Decimal`, not binary floating-point arithmetic.
- **Price limitation:** the demo uses one reference price per token. This is not a historical, timestamp-aligned price methodology.

## Example demo results

The synthetic fixtures intentionally contain successful, failed, matched, mismatched and missing records. The expected high-level results are:

- 3 settlement transactions: 2 successful and 1 failed;
- 2 matched trades;
- 1 mismatched trade;
- 1 trade associated with a failed settlement;
- 1 indexed trade without an on-chain counterpart;
- 1 on-chain event without an indexed counterpart;
- `$4,500.00` illustrative sell-side volume for matched trades;
- `$4.00` illustrative recorded fees.

```sh
(.venv) Xi@X onchain-accounting-mvp % python -m onchain_accounting demo      
Imported  3 settlements from settlements.csv
Imported  5 indexed trades from indexed_trades.csv
Imported  5 onchain trades from onchain_trades.csv
Imported  3 prices from token_prices.csv

Reconciliation completed:
{
  "MATCHED": 2,
  "SETTLEMENT_FAILED": 1,
  "MISMATCH": 1,
  "MISSING_ONCHAIN_TRADE": 1,
  "MISSING_INDEXED_TRADE": 1
}

On-Chain Accounting — MVP Report
===========================================
Settlement transactions : 3
Successful settlements  : 2
Failed settlements      : 1
Indexed trades          : 5
On-chain trade events   : 5
Matched trades          : 2
Settled volume (USD)    : $4500.00
Recorded fees (USD)     : $4.00
Gas spent               : 0.00914500 ETH
Gas value (USD)         : $32.01

Reconciliation results
-----------------------
MATCHED                      2
MISMATCH                     1
MISSING_INDEXED_TRADE        1
MISSING_ONCHAIN_TRADE        1
SETTLEMENT_FAILED            1

Executor volume (USD)
--------------------
0x1111111111111111111111111111111111111111: $4500.00

Note: USD amounts use the single reference price supplied for each token; this is a demo valuation, not historical market pricing.
```

## Tests and automation

The test suite uses Python's built-in `unittest` framework and covers:

- token amount conversion for different decimal counts;
- idempotent CSV imports;
- input validation;
- expected reconciliation classifications;
- exclusion of unreconciled trades from volume; and
- transaction-level gas accounting.

GitHub Actions runs the test suite against Python 3.10–3.13 on pushes and pull requests.

## Future extensions

This MVP is not a production-grade implementation, future extensions:

1. An RPC or indexer adapter to fetch canonical blocks, transaction receipts and event logs.
2. Versioned ABI and contract-address configuration for each supported protocol and chain.
3. Block-hash tracking, confirmation policies and reorganisation recovery.
4. Chain-aware database keys and native-gas-token metadata before supporting multiple networks.
5. Timestamped historical price observations with a documented stale-price policy.
6. Protocol-specific fee semantics and token-decimal metadata validation.
7. More comprehensive accounting controls, audit trails and reproducible backfills.
8. PostgreSQL or ClickHouse, dbt, Dagster and monitoring if data volume or operational needs justify them.

The project intentionally separates normalized data ingestion from accounting and reconciliation so that real data providers can be added without rewriting the core comparison logic.

## Disclaimer

This is an independent educational portfolio project. It is not affiliated with any blockchain protocol, exchange, indexer or data provider. It is not an audited accounting system or financial advice. Verify contract addresses, event definitions, API schemas, data provenance and accounting treatment before relying on any result.