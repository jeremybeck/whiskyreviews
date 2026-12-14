#!/usr/bin/env python3
"""Write a deterministic inventory of the saved catalog inputs."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.catalog.audit import audit_run
from src.local_store import DEFAULT_STORE, LocalStore


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store-dir", type=Path, default=DEFAULT_STORE)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expression-report", type=Path)
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(args.store_dir.resolve()):
        parser.error("Write the report outside the source store")
    try:
        expression_report = (json.loads(args.expression_report.read_text(encoding="utf-8"))
                             if args.expression_report else None)
        report = audit_run(LocalStore(args.store_dir), args.run_id, expression_report)
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(report, output, sort_keys=True, indent=2)
            output.write("\n")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
