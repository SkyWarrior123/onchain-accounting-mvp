from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import sys

from .accounting import build_report
from .database import init_db, session
from .ingestion import import_csv
from .reconciliation import reconcile

DEFAULT_DB = Path("data/onchain_accounting.db")
DEFAULT_DEMO = Path(__file__).resolve().parent.parent / "data" / "demo"


def _print_report(report: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(report, indent=2))
        return
    print("\nOn-Chain Accounting — MVP Report")
    print("=" * 43)
    print(f"Settlement transactions : {report['settlement_transactions']}")
    print(f"Successful settlements  : {report['successful_settlements']}")
    print(f"Failed settlements      : {report['failed_settlements']}")
    print(f"Indexed trades          : {report['indexed_trades']}")
    print(f"On-chain trade events   : {report['onchain_trade_events']}")
    print(f"Matched trades          : {report['matched_trades']}")
    print(f"Settled volume (USD)    : ${report['settled_volume_usd']}")
    print(f"Recorded fees (USD)     : ${report['recorded_protocol_fees_usd']}")
    print(f"Gas spent               : {report['gas_spent_eth']} ETH")
    if report["gas_spent_usd"] is not None:
        print(f"Gas value (USD)         : ${report['gas_spent_usd']}")
    print("\nReconciliation results")
    print("-" * 23)
    for status, count in sorted(report["reconciliation"].items()):
        print(f"{status:28} {count}")
    print("\nExecutor volume (USD)")
    print("-" * 20)
    if report["executor_volume_usd"]:
        for executor, amount in report["executor_volume_usd"].items():
            print(f"{executor}: ${amount}")
    else:
        print("No matched executor volume available.")
    print(f"\nNote: {report['valuation_note']}\n")


def _load_demo(conn: sqlite3.Connection, demo_dir: Path, quiet: bool = False) -> None:
    datasets = (
        ("settlements", "settlements.csv"),
        ("indexed_trades", "indexed_trades.csv"),
        ("onchain_trades", "onchain_trades.csv"),
        ("prices", "token_prices.csv"),
    )
    for kind, filename in datasets:
        path = demo_dir / filename
        count = import_csv(conn, kind, path)
        if not quiet:
            print(f"Imported {count:>2} {kind.replace('_', ' ')} from {filename}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="onchain-accounting",
        description="A lightweight SQLite-based blockchain settlement accounting and reconciliation MVP.",
    )
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help=f"SQLite database path (default: {DEFAULT_DB})")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="Create the local SQLite database schema")
    sub.add_parser("load-demo", help="Load the included synthetic CSV dataset")
    sub.add_parser("reconcile", help="Compare indexed trades with on-chain event exports")

    imp = sub.add_parser("import-csv", help="Import one normalized CSV dataset")
    imp.add_argument("--kind", required=True, choices=["settlements", "indexed_trades", "onchain_trades", "prices"])
    imp.add_argument("--file", required=True, type=Path)

    report = sub.add_parser("report", help="Print the accounting and reconciliation report")
    report.add_argument("--json", action="store_true", help="Print machine-readable JSON")

    demo = sub.add_parser("demo", help="Initialize, load sample data, reconcile and report")
    demo.add_argument("--data-dir", type=Path, default=DEFAULT_DEMO)
    demo.add_argument("--json", action="store_true", help="Print report as JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "init":
            init_db(args.db)
            print(f"Initialized database: {args.db}")
            return 0

        init_db(args.db)
        with session(args.db) as conn:
            if args.command == "load-demo":
                _load_demo(conn, DEFAULT_DEMO)
            elif args.command == "import-csv":
                count = import_csv(conn, args.kind, args.file)
                print(f"Imported {count} rows from {args.file}")
            elif args.command == "reconcile":
                counts = reconcile(conn)
                print(json.dumps(counts, indent=2))
            elif args.command == "report":
                _print_report(build_report(conn), args.json)
            elif args.command == "demo":
                _load_demo(conn, args.data_dir, quiet=args.json)
                counts = reconcile(conn)
                report_data = build_report(conn)
                if args.json:
                    print(json.dumps(report_data, indent=2))
                else:
                    print("\nReconciliation completed:")
                    print(json.dumps(counts, indent=2))
                    _print_report(report_data, as_json=False)
        return 0
    except (OSError, sqlite3.Error, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1