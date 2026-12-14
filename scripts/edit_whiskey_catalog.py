#!/usr/bin/env python3
"""Preview or apply an approved catalog batch and replay its journal."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.catalog.database import connect
from src.catalog.decisions import apply_decisions, preview_decisions, replay_decisions, reverse_decision


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path)
    sub = parser.add_subparsers(dest="command", required=True)
    preview = sub.add_parser("preview")
    preview.add_argument("actions", type=Path)
    replay = sub.add_parser("replay")
    replay.add_argument("journal", type=Path)
    apply = sub.add_parser("apply")
    apply.add_argument("preview", type=Path)
    reverse = sub.add_parser("reverse")
    reverse.add_argument("target_id")
    for command in (apply, reverse):
        command.add_argument("journal", type=Path)
        command.add_argument("--operation-id", required=True)
        command.add_argument("--reviewer", required=True)
        command.add_argument("--reason", required=True)
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error("Stage and migrate the database before recording decisions")
    try:
        with closing(connect(args.database)) as conn:
            if args.command == "preview":
                result = preview_decisions(conn, json.loads(args.actions.read_text(encoding="utf-8")))
            elif args.command == "replay":
                result = {"replayed": replay_decisions(conn, args.journal)}
            else:
                metadata = dict(operation_id=args.operation_id, reviewer=args.reviewer, reason=args.reason)
                if args.command == "apply":
                    reviewed = json.loads(args.preview.read_text(encoding="utf-8"))
                    result = apply_decisions(conn, args.journal, reviewed, **metadata)
                else:
                    result = reverse_decision(conn, args.journal, args.target_id, **metadata)
        print(json.dumps(result, indent=2, sort_keys=True))
    except (ValueError, OSError, sqlite3.Error, KeyError, TypeError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
