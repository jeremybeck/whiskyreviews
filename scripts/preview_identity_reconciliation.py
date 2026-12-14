#!/usr/bin/env python3
"""Preview candidate reconciliation without modifying identity records."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.identity_reconciliation import preview
from src.local_store import LocalStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--store-dir', type=Path, default=ROOT / 'data' / 'local_store')
    parser.add_argument('--output', type=Path, default=ROOT / 'data' / 'local_store' / 'reports' / 'identity-preview.json')
    args = parser.parse_args()
    store = LocalStore(args.store_dir)
    with store.run_lock():
        result = preview(list(store.records('review_unit_identities')), list(store.records('canonical_whiskeys')))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, default=str) + '\n')
    print(json.dumps({'groups': len(result['groups']), 'summary': result['summary'], 'path': str(args.output)}, indent=2))


if __name__ == '__main__': main()
