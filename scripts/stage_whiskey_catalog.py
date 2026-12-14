#!/usr/bin/env python3
"""Import a saved extraction run and review archive into a staging database."""
import argparse
from contextlib import closing
from dataclasses import asdict
import json
import sqlite3
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.catalog.database import connect, migrate
from src.catalog.importer import import_run
from src.catalog.reviews import materialize_tastings
from src.local_store import DEFAULT_STORE, LocalStore


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store-dir", type=Path, default=DEFAULT_STORE)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--resolve-tastings", action="store_true",
                        help="Resolve verified review units after import")
    args = parser.parse_args()
    if args.database.resolve().is_relative_to(args.store_dir.resolve()):
        parser.error("Place the staging database outside the source store")
    try:
        with closing(connect(args.database)) as connection:
            migrate(connection)
            result = import_run(connection, LocalStore(args.store_dir), args.archive, args.run_id)
            report = asdict(result)
            if args.resolve_tastings:
                report["tastings"] = materialize_tastings(connection, args.run_id)
        print(json.dumps(report, indent=2, sort_keys=True))
    except (ValueError, sqlite3.Error, OSError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
