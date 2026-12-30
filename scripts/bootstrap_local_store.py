#!/usr/bin/env python3
"""Read-only MongoDB snapshot into a local JSON store."""
from __future__ import annotations
import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.run_whiskey_pipeline import database
from src.local_store import DEFAULT_STORE, LocalStore, serialize
from src.raw_response_archive import load_response

COLLECTIONS = ('submissions', 'extraction_runs', 'extraction_run_items', 'post_extractions',
               'review_units', 'canonical_whiskeys', 'review_unit_identities',
               'review_unit_sensory_evidence', 'request_receipts', 'whiskey_sensory_profiles',
               'review_identities', 'review_sensory_evidence')


def bootstrap(db, store, run_id):
    marker = store.get('_meta', 'bootstrap')
    if marker and marker.get('status') == 'complete':
        if marker.get('run_id') != run_id: raise ValueError('Local store contains another run')
        return marker
    run = db.extraction_runs.find_one({'run_id': run_id})
    if not run: raise ValueError(f'Run not found: {run_id}')
    manifest = {'_id': 'bootstrap', 'run_id': run_id, 'status': 'copying', 'collections': {}}
    store.put('_meta', manifest)
    for name in COLLECTIONS:
        query = {'run_id': {'$in': [run_id, run['reuse_from_run']]}} if name == 'extraction_run_items' and run.get('reuse_from_run') else {'run_id': run_id} if name == 'extraction_run_items' else {}
        digest = hashlib.sha256(); count = 0
        for doc in db[name].find(query).sort('_id', 1).batch_size(250):
            store.put(name, doc)
            if serialize(store.get(name, doc['_id'])) != serialize(doc): raise ValueError(f'Verification failed: {name}')
            digest.update(serialize(doc)); count += 1
            if name == 'post_extractions' and doc.get('status') != 'complete' and doc.get('raw_archive'):
                load_response(doc['raw_archive'])
            if count % 2500 == 0: print(f'{name}: copied {count}', flush=True)
        check = hashlib.sha256(); source_count = 0
        for doc in db[name].find(query).sort('_id', 1).batch_size(250):
            check.update(serialize(doc)); source_count += 1
        local_count = sum(1 for _ in store.records(name))
        if source_count != count or check.hexdigest() != digest.hexdigest() or local_count != count:
            raise RuntimeError(f'{name} changed during export or local snapshot contains extra records; resolve before retrying')
        manifest['collections'][name] = {'count': count, 'sha256': digest.hexdigest()}
        store.put('_meta', manifest)
        print(f'{name}: verified {count}', flush=True)
    manifest['status'] = 'complete'
    store.put('_meta', manifest)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-id', default='whiskey-full-multi-v2')
    parser.add_argument('--store-dir', type=Path, default=DEFAULT_STORE)
    args = parser.parse_args()
    store = LocalStore(args.store_dir)
    with store.run_lock(): bootstrap(database(), store, args.run_id)
    return 0

if __name__ == '__main__': raise SystemExit(main())
