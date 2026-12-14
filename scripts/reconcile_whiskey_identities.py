#!/usr/bin/env python3
"""Preview, explicitly apply, or roll back local whiskey identity assignments."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.identity_journal import apply_assignments, apply_creation, apply_creations, apply_merges, rollback_assignments
from src.identity_reconciliation import preview
from src.local_store import LocalStore


def write_report(path: Path, result: dict) -> None:
    """Stream compact JSON to an atomic replacement in the target directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.pending-report-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(result, stream, ensure_ascii=False, default=str, separators=(',', ':'))
            stream.write('\n'); stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try: os.fsync(directory_fd)
        finally: os.close(directory_fd)
    finally:
        if os.path.exists(temporary): os.unlink(temporary)


def require_current_plan(plan: dict) -> None:
    from src.identity_reconciliation import RULE_VERSION
    from src.identity_rules import RULE_VERSION as MATCH_RULE_VERSION
    if plan.get('version') != RULE_VERSION or plan.get('matching_rule_version') != MATCH_RULE_VERSION:
        raise ValueError('Preview uses old reconciliation rules; generate a new preview')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--store-dir', type=Path, default=ROOT / 'data/local_store')
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('preview')
    p.add_argument('--output', type=Path)
    p = sub.add_parser('expressions', help='Preview expression-level links without resolving releases')
    p.add_argument('--output', type=Path)
    p = sub.add_parser('expression-profiles', help='Build expression-level tasting summaries without API calls')
    p.add_argument('--run-id', required=True)
    p.add_argument('--snapshot', type=Path)
    p.add_argument('--output', type=Path)
    p.add_argument('--examples', type=Path)
    p.add_argument('--include-provisional', action='store_true', help='Include explicitly labeled name-only groups')
    p = sub.add_parser('producer-candidates', help='Export unverified producer leads with source references')
    p.add_argument('--plan', type=Path)
    p.add_argument('--output', type=Path)
    p = sub.add_parser('apply')
    p.add_argument('plan', type=Path)
    selection = p.add_mutually_exclusive_group(required=True)
    selection.add_argument('--groups', type=Path, help='JSON array of selected group IDs')
    selection.add_argument('--all-proposed', action='store_true')
    p = sub.add_parser('rollback')
    p.add_argument('plan_id')
    p = sub.add_parser('merge-plan', help='Prepare an explicit merge of two canonical records')
    p.add_argument('source_whiskey_id')
    p.add_argument('target_whiskey_id')
    p.add_argument('--output', type=Path, required=True)
    p = sub.add_parser('duplicates', help='Find candidate duplicate canonicals for manual review')
    p.add_argument('--limit', type=int, default=5000)
    p.add_argument('--output', type=Path)
    p = sub.add_parser('merge', help='Apply an inspected merge plan')
    p.add_argument('plan', type=Path)
    p = sub.add_parser('create', help='Create one inspected canonical proposal')
    p.add_argument('plan', type=Path)
    p.add_argument('group_id')
    p = sub.add_parser('create-batch', help='Apply explicitly selected distinct-release proposals')
    p.add_argument('plan', type=Path)
    selection = p.add_mutually_exclusive_group(required=True)
    selection.add_argument('--groups', type=Path, help='JSON array of selected group IDs')
    selection.add_argument('--all-proposed', action='store_true')
    p = sub.add_parser('score', help='Optionally score ambiguous pairs without applying assignments')
    p.add_argument('plan', type=Path)
    p.add_argument('--limit', type=int, default=50, help='Maximum distinct pairs (at most 300)')
    p.add_argument('--max-cost', type=float, default=1.0, help='Estimated cost ceiling, at most $1')
    p.add_argument('--output', type=Path)
    p = sub.add_parser('audit', help='Summarize manually labeled scoring examples')
    p.add_argument('path', type=Path)
    p.add_argument('--threshold', type=float, default=.95)
    args = parser.parse_args()
    store = LocalStore(args.store_dir)
    with store.run_lock():
        if args.command == 'preview':
            result = preview(list(store.records('review_unit_identities')), list(store.records('canonical_whiskeys')))
            output = args.output or store.root / 'reports/identity-reconciliation.json'
            write_report(output, result)
            print(json.dumps({'plan_id': result['plan_id'], 'summary': result['summary'], 'path': str(output)}, indent=2))
        elif args.command == 'expressions':
            from src.identity_expressions import preview_expressions
            result = preview_expressions(list(store.records('review_unit_identities')), list(store.records('review_units')))
            output = args.output or store.root / 'reports/expression-preview.json'
            write_report(output, result)
            print(json.dumps({'input_hash': result['input_hash'], 'summary': result['summary'], 'path': str(output)}, indent=2))
        elif args.command == 'expression-profiles':
            from src.expression_profiles import build_expression_profiles, expression_examples
            run = next((r for r in store.records('extraction_runs') if r.get('run_id') == args.run_id), None)
            if not run: parser.error('Unknown extraction run')
            snapshot_path = args.snapshot or store.root / 'reports/expression-preview.json'
            snapshot = json.loads(snapshot_path.read_text())
            result = build_expression_profiles(snapshot, run, list(store.records('extraction_run_items')),
                list(store.records('submissions')), list(store.records('review_unit_identities')),
                list(store.records('review_units')), list(store.records('review_unit_sensory_evidence')),
                include_provisional=args.include_provisional)
            suffix = '-with-provisional' if args.include_provisional else ''
            output = args.output or store.root / 'reports' / ('expression-profiles' + suffix + '.json')
            examples = args.examples or store.root / 'reports' / ('expression-examples' + suffix + '.md')
            write_report(output, result)
            examples.parent.mkdir(parents=True, exist_ok=True)
            examples.write_text(expression_examples(result))
            print(json.dumps({'profiles': len(result['profiles']), 'summary': result['summary'], 'path': str(output), 'examples': str(examples)}, indent=2))
        elif args.command == 'producer-candidates':
            from src.producer_candidates import producer_candidates
            plan_path = args.plan or store.root / 'reports/identity-reconciliation.json'
            plan = json.loads(plan_path.read_text())
            require_current_plan(plan)
            result = producer_candidates(plan, list(store.records('canonical_whiskeys')),
                                         list(store.records('review_unit_identities')), list(store.records('submissions')),
                                         list(store.records('review_units')))
            output = args.output or store.root / 'reports/producer-candidates.json'
            write_report(output, result)
            print(json.dumps({'summary': result['summary'], 'path': str(output)}, indent=2))
        elif args.command == 'apply':
            plan = json.loads(args.plan.read_text())
            groups = plan['groups']
            if args.groups:
                selected = json.loads(args.groups.read_text())
                if not isinstance(selected, list) or not all(isinstance(x, str) for x in selected):
                    parser.error('--groups must contain a JSON array of group IDs')
                unknown = set(selected) - {g['group_id'] for g in groups}
                if unknown: parser.error('Unknown group IDs: ' + ', '.join(sorted(unknown)))
                groups = [g for g in groups if g['group_id'] in selected]
            actions = [action for group in groups for action in group['proposed_actions']]
            if not actions: parser.error('Selection contains no proposed assignments')
            from src.durable_identity import digest
            operation_id = digest({'plan_id': plan['plan_id'], 'actions': actions})
            if not store.get('identity_journals', operation_id): require_current_plan(plan)
            journal = apply_assignments(store, operation_id, actions)
            print(json.dumps({'operation_id': operation_id, 'status': journal['status'], 'assignments': len(actions)}, indent=2))
        elif args.command == 'rollback':
            journal = rollback_assignments(store, args.plan_id)
            print(json.dumps({'operation_id': args.plan_id, 'status': journal['status']}, indent=2))
        elif args.command == 'duplicates':
            from src.identity_reconciliation import duplicate_candidates
            if args.limit < 1: parser.error('Limit must be positive')
            result = duplicate_candidates(list(store.records('canonical_whiskeys')), args.limit)
            output = args.output or store.root / 'reports/canonical-duplicates.json'
            write_report(output, result)
            print(json.dumps({'count': result['count'], 'truncated': result['truncated'], 'path': str(output)}, indent=2))
        elif args.command == 'merge-plan':
            from src.durable_identity import digest
            from src.durable_models import WhiskeyIdentityFacts
            from src.identity_rules import compare
            rows = {c['whiskey_id']: c for c in store.records('canonical_whiskeys')}
            source, target = rows.get(args.source_whiskey_id), rows.get(args.target_whiskey_id)
            if not source or not target or source == target: parser.error('Two distinct canonical IDs are required')
            comparison = compare(WhiskeyIdentityFacts.model_validate(source['facts']), WhiskeyIdentityFacts.model_validate(target['facts']))
            plan = {'source_whiskey_id': source['whiskey_id'], 'target_whiskey_id': target['whiskey_id'],
                    'expected_source_hash': digest(source), 'expected_target_hash': digest(target),
                    'source_facts': source['facts'], 'target_facts': target['facts'],
                    'conflicts': list(comparison.hard_conflicts), 'missing': list(comparison.missing)}
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(plan, indent=2, default=str) + '\n')
            print(json.dumps({'path': str(args.output), 'conflicts': plan['conflicts'], 'missing': plan['missing']}, indent=2))
        elif args.command == 'merge':
            from src.durable_identity import digest
            plan = json.loads(args.plan.read_text())
            operation_id = digest({'merge': plan})
            journal = apply_merges(store, operation_id, [plan])
            print(json.dumps({'operation_id': operation_id, 'status': journal['status']}, indent=2))
        elif args.command == 'create':
            from src.durable_identity import digest
            plan = json.loads(args.plan.read_text())
            group = next((g for g in plan['groups'] if g['group_id'] == args.group_id), None)
            if not group or not group.get('proposed_creation'): parser.error('Group has no creation proposal')
            proposal = group['proposed_creation']
            operation_id = digest({'plan_id': plan['plan_id'], 'create': proposal})
            if not store.get('identity_journals', operation_id): require_current_plan(plan)
            journal = apply_creation(store, operation_id, proposal)
            print(json.dumps({'operation_id': operation_id, 'status': journal['status']}, indent=2))
        elif args.command == 'create-batch':
            from src.durable_identity import digest
            plan = json.loads(args.plan.read_text())
            groups = plan['groups']
            if args.groups:
                selected = json.loads(args.groups.read_text())
                if not isinstance(selected, list) or not all(isinstance(x, str) for x in selected):
                    parser.error('--groups must contain a JSON array of group IDs')
                lookup = {g['group_id']: g for g in groups}
                unknown = set(selected) - set(lookup)
                if unknown: parser.error('Unknown group IDs: ' + ', '.join(sorted(unknown)))
                owner_ids = {lookup[uid].get('creation_group_id', uid) for uid in selected}
                groups = [g for g in groups if g['group_id'] in owner_ids]
            proposals = [g['proposed_creation'] for g in groups if g.get('proposed_creation')]
            if not proposals: parser.error('Selection contains no creation proposals')
            operation_id = digest({'plan_id': plan['plan_id'], 'creations': proposals})
            if not store.get('identity_journals', operation_id): require_current_plan(plan)
            journal = apply_creations(store, operation_id, proposals)
            print(json.dumps({'operation_id': operation_id, 'status': journal['status'], 'canonicals': len(proposals),
                              'assignments': sum(len(p['identities']) for p in proposals)}, indent=2))
        elif args.command == 'audit':
            from src.identity_scoring import audit_summary
            if not 0 <= args.threshold <= 1: parser.error('Threshold must be between 0 and 1')
            print(json.dumps(audit_summary(json.loads(args.path.read_text()), args.threshold), indent=2))
        else:
            from src.identity_scoring import score_pairs, audit_rows
            from scripts.run_whiskey_pipeline import openai_client
            plan = json.loads(args.plan.read_text())
            canonicals = {c['whiskey_id']: c for c in store.records('canonical_whiskeys')}
            pairs = []
            for group in plan['groups']:
                if group['classification'] not in ('single_compatible_candidate', 'multiple_compatible_candidates'): continue
                for comparison in group['comparisons']:
                    canonical = canonicals.get(comparison['whiskey_id'])
                    if canonical and not comparison['conflicts']:
                        pairs.append({'group_id': group['group_id'], 'whiskey_id': canonical['whiskey_id'],
                                      'left': group['facts'], 'right': canonical['facts']})
            result = score_pairs(store, openai_client(), pairs, max_pairs=args.limit, max_cost=args.max_cost)
            output = args.output or store.root / 'reports/identity-scores.json'
            write_report(output, result)
            audit_path = output.with_name(output.stem + '-audit.json')
            existing_audit = json.loads(audit_path.read_text()) if audit_path.exists() else []
            if not any(row.get('human_match') is not None or row.get('notes') for row in existing_audit):
                audit_path.write_text(json.dumps(audit_rows(result['results']), indent=2, default=str) + '\n')
            print(json.dumps({k: result[k] for k in ('calls', 'pairs', 'estimated_cost_usd', 'model', 'failure')}, indent=2))
            if result['failure']: return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
