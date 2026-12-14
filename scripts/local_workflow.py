"""Command dispatch for the local structured workflow."""
from __future__ import annotations
import json
from pathlib import Path
from uuid import uuid4

from src.durable_identity import digest, normalise, now, signature
from src.durable_models import WhiskeyIdentityFacts
from src.local_pipeline import LocalRepository
from src.local_store import LocalStore


def dispatch(args, database, openai_client):
    store = LocalStore(args.store_dir)
    with store.run_lock():
        marker = store.get('_meta', 'bootstrap')
        if not marker or marker.get('status') != 'complete':
            if args.command not in ('run', 'bootstrap-local'):
                raise ValueError('Local store not initialized; run bootstrap-local first')
            from scripts.bootstrap_local_store import bootstrap
            bootstrap(database(), store, args.run_id)
        if args.command == 'bootstrap-local': return 0
        print('Loading local JSON records...', flush=True)
        repo = LocalRepository(store)
        if args.command in ('run', 'resume'):
            run = repo.runs.get(args.run_id)
            if not run: raise ValueError('Run not found in local snapshot')
            if args.command == 'run' and (run.get('model') != args.model or run.get('limit') != args.limit or run.get('force_extract') != args.force_extract or run.get('reuse_from_run') != args.reuse_from_run):
                raise ValueError('Run configuration differs from snapshot')
            if args.command == 'run':
                ids_file = getattr(args, 'ids_file', None)
                ids = json.loads(ids_file.read_text()) if ids_file else None
                if ids is not None and (not isinstance(ids, list) or not all(isinstance(x, str) for x in ids)):
                    raise ValueError('--ids-file must contain a JSON array of review IDs')
                if (sorted(ids) if ids is not None else None) != run.get('selected_ids'):
                    raise ValueError('Selected source IDs differ from snapshot')
            print(f"Run {args.run_id}: {run['sample_count']} eligible reviews", flush=True)
            print(json.dumps(repo.run(openai_client(), args.run_id, args.workers, args.max_cost_usd), indent=2))
        elif args.command == 'retry-errors':
            count = 0
            for (rid, _), item in repo.items.items():
                if rid == args.run_id and item.get('status') == 'error' and (not args.error_contains or args.error_contains in item.get('error', '')):
                    item['status'] = 'pending'; repo.save('extraction_run_items', item); count += 1
            print(f'Marked {count} items pending')
        elif args.command == 'profiles':
            if not args.run_id: raise ValueError('Local profiles require --run-id')
            print(f'Rebuilt {repo.rebuild_profiles(args.run_id)} structured profiles')
        elif args.command == 'report':
            from src.multi_review_pipeline import report_markdown
            if args.output == Path(__file__).resolve().parents[1] / 'data':
                args.output = store.root / 'reports'
            report = repo.report(args.run_id); args.output.mkdir(parents=True, exist_ok=True)
            (args.output / f'{args.run_id}.json').write_text(json.dumps(report, indent=2, default=str) + '\n')
            (args.output / f'{args.run_id}.md').write_text(report_markdown(report))
            print(json.dumps(report, indent=2, default=str))
        elif args.command == 'review-queue':
            if not args.units: raise ValueError('Local review-queue requires --units')
            if args.action == 'export':
                rows = []
                allowed = {item.get('post_extraction_id') for (rid, _), item in repo.items.items() if not args.run_id or rid == args.run_id}
                for unit in repo.data['review_units'].values():
                    if args.run_id and unit['post_extraction_id'] not in allowed: continue
                    identity = repo.identities.get(unit['_id']) or {}
                    if unit.get('attribution_status') != 'clear' or identity.get('status') != 'resolved':
                        rows.append({'review_unit_id': unit['_id'], 'unit': unit, 'identity': identity, 'whiskey_id': None,
                                     'create_whiskey': False, 'confirm_attribution': False, 'source_sections': unit.get('source_sections', [])})
                args.path.write_text(json.dumps(rows, indent=2, default=str) + '\n'); print(f'Exported {len(rows)} unit cases')
            else:
                from src.multi_review_models import SourceSpan
                from src.corpus_pipeline import source_digest
                from src.shadow_pipeline import source_from_submission
                rows = json.loads(args.path.read_text()); applied = 0
                for row in rows:
                    uid = row['review_unit_id']; unit = repo.data['review_units'].get(uid); prior = repo.identities.get(uid)
                    if not unit or not prior: raise ValueError(f'Unknown unit {uid}')
                    if row.get('confirm_attribution'):
                        doc = repo.data['submissions'].get(str(unit['source_post_id'])); source = source_from_submission(doc) if doc else None
                        if not source or source_digest(source) != unit['source_hash']: raise ValueError(f'Source changed for {uid}')
                        spans = [SourceSpan.model_validate(x) for x in row.get('source_sections', [])]
                        if not spans or any(x.end > len(source.review_text) for x in spans): raise ValueError(f'Invalid source spans for {uid}')
                        for other in repo.units[unit['post_extraction_id']]:
                            if other['_id'] != uid and other.get('attribution_status') == 'clear' and any(a.start < b['end'] and b['start'] < a.end for a in spans for b in other.get('source_sections', [])):
                                raise ValueError(f'Unit {uid} overlaps a clear sibling')
                        unit.setdefault('attribution_history', []).append({'at': now(), 'previous_status': unit.get('attribution_status'), 'previous_sections': unit.get('source_sections')})
                        unit.update(attribution_status='clear', source_sections=[x.model_dump(mode='json') for x in spans]); repo.save('review_units', unit); applied += 1
                    identifier = row.get('whiskey_id'); facts = WhiskeyIdentityFacts.model_validate(row.get('facts', prior['facts']))
                    if row.get('create_whiskey'):
                        sig = signature(facts); existing = repo.signatures.get(sig)
                        if existing: identifier = existing['whiskey_id']
                        else:
                            identifier = str(uuid4()); canonical = {'_id': sig, 'signature': sig, 'whiskey_id': identifier, 'facts': facts.model_dump(mode='json'), 'aliases': [facts.whiskey_name], 'normalized_aliases': [normalise(facts.whiskey_name)], 'provenance': [{'collection': 'review_units', 'document_id': uid}], 'history': []}
                            repo.save('canonical_whiskeys', canonical); repo.signatures[sig] = canonical
                    if identifier:
                        if not any(x.get('whiskey_id') == identifier for x in repo.data['canonical_whiskeys'].values()): raise ValueError(f'Unknown whiskey {identifier}')
                        prior.setdefault('history', []).append({'at': now(), 'previous_whiskey_id': prior.get('whiskey_id'), 'previous_status': prior.get('status'), 'previous_facts': prior.get('facts')})
                        prior.update(whiskey_id=identifier, status='resolved', reason=None, method='manual', facts=facts.model_dump(mode='json')); repo.save('review_unit_identities', prior); applied += 1
                    for profile in repo.data['whiskey_sensory_profiles'].values():
                        if uid in profile.get('evidence_ids', []): profile['stale'] = True; repo.save('whiskey_sensory_profiles', profile)
                print(f'Applied {applied} unit decisions; rebuild profiles to reflect them')
        else: raise ValueError(f'{args.command} is not available in the local workflow')
    return 0
