#!/usr/bin/env python3
"""Prepare reviewed core expression actions without changing the database."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.catalog.curation import CoreExpression, propose_core_actions
from src.catalog.database import connect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--products", type=Path, default=Path("catalog/core_expressions.json"))
    parser.add_argument("--run-id", default="whiskey-full-multi-v2")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        products = [CoreExpression(**row) for row in json.loads(args.products.read_text(encoding="utf-8"))]
        with closing(connect(args.database, read_only=True)) as conn:
            result = propose_core_actions(conn, args.run_id, products)
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(result, output, sort_keys=True, indent=2)
            output.write("\n")
    except (OSError, sqlite3.Error, ValueError, TypeError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
