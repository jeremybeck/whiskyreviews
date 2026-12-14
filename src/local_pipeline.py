"""Local JSON implementation of the structured whiskey workflow."""
from __future__ import annotations

import concurrent.futures
import json
import re
import threading
import time
from collections import Counter, defaultdict
from uuid import uuid4

from .corpus_aggregation import aggregate_axes, aggregate_family_probabilities, aggregate_mentions
from .corpus_models import StructuredReviewEvidence
from .corpus_pipeline import source_digest
from .decision_extraction import PRICE_PER_MILLION, REGIONS_BY_COUNTRY, _metrics
from .durable_identity import compatible, digest, distinct_release, normalise, now, signature, source_hash, valid_country_region
from .durable_models import WhiskeyIdentityFacts
from .identity_rules import has_identity_anchor, normalize_producer, semantic_exact
from .multi_review_models import ExtractedPost, review_unit_id, verified_sections
from .multi_review_pipeline import PROMPT, VERSION, _parse_provider_body, fingerprint, threshold_tags
from .raw_response_archive import find_orphan, load_response, write_response
from .shadow_pipeline import source_from_submission
from .whiskey_tasting_ontology import FlavorFamily, ONTOLOGY_VERSION


class LocalRepository:
    """Purpose-specific indexes backed by atomic per-record JSON files."""
    collections = ('submissions', 'extraction_runs', 'extraction_run_items', 'post_extractions',
                   'review_units', 'canonical_whiskeys', 'review_unit_identities',
                   'review_unit_sensory_evidence', 'request_receipts', 'whiskey_sensory_profiles',
                   'review_identities', 'review_sensory_evidence')

    def __init__(self, store):
        self.store = store
        self.lock = threading.RLock()
        self.data = {name: {str(x['_id']): x for x in store.records(name)} for name in self.collections}
        self.reindex()

    def reindex(self):
        self.items = {(x['run_id'], x['review_id']): x for x in self.data['extraction_run_items'].values()}
        self.runs = {x['run_id']: x for x in self.data['extraction_runs'].values()}
        self.identities = {x['review_unit_id']: x for x in self.data['review_unit_identities'].values()}
        self.evidence = {x['review_unit_id']: x for x in self.data['review_unit_sensory_evidence'].values()}
        self.legacy_identities = {x['review_id']: x for x in self.data['review_identities'].values()}
        self.signatures = {x['signature']: x for x in self.data['canonical_whiskeys'].values() if x.get('signature')}
        self.aliases = defaultdict(list)
        self.producers = defaultdict(list)
        for row in self.data['canonical_whiskeys'].values():
            for alias in row.get('normalized_aliases', []): self.aliases[alias].append(row)
            for field in ('distillery', 'bottler'):
                value = normalize_producer(row.get('facts', {}).get(field), field)
                if value: self.producers[value].append(row)
        self.units = defaultdict(list)
        for unit in self.data['review_units'].values(): self.units[unit['post_extraction_id']].append(unit)
        self.receipts = defaultdict(list)
        for receipt in self.data['request_receipts'].values(): self.receipts[receipt['post_extraction_id']].append(receipt)

    def save(self, collection, row):
        with self.lock:
            self.store.put(collection, row)
            self.data[collection][str(row['_id'])] = row

    def identity(self, unit, facts, source, single, issue):
        uid = unit['_id']
        with self.lock:
            if uid in self.identities: return self.identities[uid]
            reason = issue
            previous = self.legacy_identities.get(source.uuid) if single else None
            whiskey_id, method = None, 'exact'
            if previous and previous.get('status') == 'resolved' and previous.get('source_hash') == source_hash(source) and semantic_exact(facts, WhiskeyIdentityFacts.model_validate(previous.get('facts', {}))):
                whiskey_id, method = previous.get('whiskey_id'), 'verified_single_identity'
            if not valid_country_region(facts): reason = reason or 'country and region conflict'
            if not has_identity_anchor(facts):
                reason = reason or 'missing product name or producer'
            sig = signature(facts)
            candidates = self.aliases[normalise(facts.whiskey_name)] if facts.whiskey_name else []
            exacts = [c for c in candidates if semantic_exact(facts, WhiskeyIdentityFacts.model_validate(c['facts']))]
            exact = exacts[0] if len(exacts) == 1 else None
            if len(exacts) > 1: reason = reason or 'multiple exact canonical candidates require review'
            if not whiskey_id and exact: whiskey_id = exact['whiskey_id']
            if not whiskey_id and candidates:
                if any(compatible(facts, WhiskeyIdentityFacts.model_validate(c['facts'])) for c in candidates): reason = reason or 'possible match has missing release details'
                elif not all(distinct_release(facts, WhiskeyIdentityFacts.model_validate(c['facts'])) for c in candidates): reason = reason or 'conflicting alias requires review'
            if not whiskey_id and not reason and not candidates:
                from thefuzz import fuzz
                possible = [c for field in ('distillery', 'bottler') for c in self.producers[normalize_producer(getattr(facts, field), field)]]
                from .identity_rules import fuzzy_release_conflict
                if any(fuzz.token_sort_ratio(normalise(facts.whiskey_name), normalise(c.get('facts', {}).get('whiskey_name'))) >= 85
                       and not fuzzy_release_conflict(facts, WhiskeyIdentityFacts.model_validate(c['facts'])) for c in possible):
                    reason = 'fuzzy-only name match requires review'
            if not whiskey_id and not reason:
                whiskey_id = str(uuid4()); method = 'new_exact'
                canonical = {'_id': sig, 'whiskey_id': whiskey_id, 'signature': sig, 'facts': facts.model_dump(mode='json'),
                             'aliases': [facts.whiskey_name], 'normalized_aliases': [normalise(facts.whiskey_name)],
                             'provenance': [{'collection': 'review_units', 'document_id': uid}], 'history': []}
                self.save('canonical_whiskeys', canonical)
                self.signatures[sig] = canonical; self.aliases[normalise(facts.whiskey_name)].append(canonical)
                for field in ('distillery', 'bottler'):
                    key = normalize_producer(getattr(facts, field), field)
                    if key: self.producers[key].append(canonical)
            row = {'_id': uid, 'review_unit_id': uid, 'source_post_id': source.uuid, 'whiskey_id': whiskey_id if not reason else None,
                   'status': 'resolved' if whiskey_id and not reason else 'pending', 'reason': reason,
                   'facts': facts.model_dump(mode='json'), 'method': method, 'history': [], 'created_at': now()}
            self.save('review_unit_identities', row); self.identities[uid] = row
            return row

    def materialize(self, post, source, extracted, receipt_id):
        rows = []
        for ordinal, review in enumerate(extracted.reviews):
            spans, reasons = verified_sections(source.review_text, review); rows.append((ordinal, review, spans, reasons))
        for i, (_, left, spans, reasons) in enumerate(rows):
            for _, right, other_spans, other_reasons in rows[i+1:]:
                if any(a.start < b.end and b.start < a.end for a in spans for b in other_spans):
                    reasons.append('Source sections overlap another product'); other_reasons.append('Source sections overlap another product')
                if signature(left.identity) == signature(right.identity):
                    reasons.append('Duplicate product identity in this post'); other_reasons.append('Duplicate product identity in this post')
        for ordinal, review, spans, reasons in rows:
            uid = review_unit_id(post['_id'], ordinal)
            unit = {'_id': uid, 'post_extraction_id': post['_id'], 'source_post_id': source.uuid, 'source_hash': post['source_hash'],
                    'ordinal': ordinal, 'product_label': review.product_label, 'source_sections': [s.model_dump(mode='json') for s in spans],
                    'attribution_status': 'needs_review' if reasons else 'clear', 'review_reasons': list(dict.fromkeys(reasons)), 'created_at': now()}
            if uid not in self.data['review_units']:
                self.save('review_units', unit); self.units[post['_id']].append(unit)
            issues = [e['reason'] for e in post.get('normalization_events', []) if e.get('review_ordinal') == ordinal and e.get('field', '').startswith('identity.')]
            self.identity(unit, review.identity, source, len(rows) == 1, '; '.join(issues) or None)
            if uid not in self.evidence:
                tasting = review.tasting.model_dump(mode='json')
                evidence = {'_id': uid, 'review_unit_id': uid, 'post_extraction_id': post['_id'], 'source_post_id': source.uuid,
                    'source_hash': post['source_hash'], 'model': post['model'], 'fingerprint': post['fingerprint'], 'ontology_version': ONTOLOGY_VERSION,
                    'observations': tasting.pop('observations'), 'core_axes': tasting, 'phases_described': [p.value for p in review.phases_described],
                    'receipt_id': receipt_id, 'family_enrichments': [], 'created_at': now()}
                self.save('review_unit_sensory_evidence', evidence); self.evidence[uid] = evidence

    def legacy(self, run, source):
        previous_run = run.get('reuse_from_run')
        if not previous_run:
            return None
        item = self.items.get((previous_run, source.uuid))
        if not item or item.get('status') != 'complete' or item.get('source_hash') != source_digest(source):
            return None
        row = self.data['review_sensory_evidence'].get(str(item.get('evidence_id')))
        if not row or row.get('status') != 'complete' or row.get('source_hash') != source_digest(source) or row.get('schema_version') != 'structured-corpus-v1':
            return None
        identity = row.get('identity_result')
        if not identity or identity.get('multiple_products') is not False or not source.review_text:
            return None
        evidence = StructuredReviewEvidence.model_validate(row)
        tasting = {**evidence.core_axes.model_dump(mode='json'), 'observations': [o.model_dump(mode='json') for o in evidence.observations]}
        result = ExtractedPost.model_validate({'reviews': [{'product_label': identity.get('whiskey_name') or 'Unknown whiskey',
            'identity': identity, 'tasting': tasting, 'phases_described': evidence.phases_described,
            'source_sections': [{'start_quote': source.review_text, 'end_quote': source.review_text}],
            'attribution_status': 'clear', 'review_reasons': []}]})
        return result, row

    def extract(self, client, run, item):
        doc = self.data['submissions'].get(str(item['source_id']))
        source = source_from_submission(doc) if doc else None
        if not source or source_digest(source) != item['source_hash']:
            item['status'] = 'source_changed'; self.save('extraction_run_items', item); return item['status']
        pid = digest({'source_post_id': source.uuid, 'source_hash': item['source_hash'], 'fingerprint': run['fingerprint']})
        item['post_extraction_id'] = pid; self.save('extraction_run_items', item)
        post = self.data['post_extractions'].get(pid) or {'_id': pid, 'source_post_id': source.uuid, 'source_hash': item['source_hash'],
            'fingerprint': run['fingerprint'], 'model': run['model'], 'schema_version': VERSION, 'status': 'pending', 'created_at': now()}
        self.save('post_extractions', post)
        receipt_id, events = post.get('receipt_id'), post.get('normalization_events', [])
        if post.get('extracted') is not None:
            extracted = ExtractedPost.model_validate(post['extracted'])
        else:
            body = post.get('provider_response')
            if body is None and post.get('raw_archive'): body = load_response(post['raw_archive'])['body']
            if body is None:
                saved = next((r for r in self.receipts.get(pid, []) if r.get('raw_response') or r.get('raw_archive')), None)
                if saved:
                    receipt_id = saved['_id']; body = saved.get('raw_response') or load_response(saved['raw_archive'])['body']
                else:
                    orphan = find_orphan(pid)
                    if orphan:
                        ref, envelope = orphan; body = envelope['body']; receipt = envelope.get('receipt')
                        if not receipt: raise ValueError('Archived response has no request receipt for recovery')
                        receipt_id = receipt['_id']; receipt = {**receipt, 'raw_archive': ref}
                        self.save('request_receipts', receipt); self.receipts[pid].append(receipt); post['raw_archive'] = ref
            if body is None:
                legacy = self.legacy(run, source)
                if legacy:
                    extracted, old = legacy
                    post['reused_from'] = {'collection': 'review_sensory_evidence', 'document_id': str(old['_id']), 'run_id': run['reuse_from_run']}
                    post.update(extracted=extracted.model_dump(mode='json'), normalization_events=events, status='materializing', receipt_id=receipt_id)
                    self.save('post_extractions', post)
                    self.materialize(post, source, extracted, receipt_id)
                    post.update(status='complete', unit_count=len(extracted.reviews), updated_at=now()); self.save('post_extractions', post)
                    item.update(status='complete' if extracted.reviews else 'no_reviews', updated_at=now()); item.pop('error', None)
                    self.save('extraction_run_items', item)
                    return item['status']
            if body is None:
                start = time.perf_counter()
                raw = client.responses.with_raw_response.parse(model=run['model'], input=PROMPT + '\n\nTitle: ' + (source.title or '') + '\nReview body:\n' + source.review_text, text_format=ExtractedPost)
                elapsed = (time.perf_counter() - start) * 1000; body = raw.http_response.json(); receipt_id = str(uuid4())
                metrics = _metrics(body, elapsed, run['model'], 'structured_outputs').model_dump(mode='json')
                if run['model'] not in PRICE_PER_MILLION.get('structured_outputs', {}): metrics['estimated_cost_usd'] = None
                receipt = {'_id': receipt_id, 'post_extraction_id': pid, 'run_id': run['run_id'], 'model': run['model'], 'method': 'structured_outputs',
                           'request_id': raw.http_response.headers.get('x-request-id'), 'metrics': metrics, 'raw_usage': body.get('usage') or {}, 'created_at': now()}
                ref = write_response(pid, body, receipt); receipt['raw_archive'] = ref
                self.save('request_receipts', receipt); self.receipts[pid].append(receipt)
                post.update(raw_archive=ref, receipt_id=receipt_id, status='received'); self.save('post_extractions', post)
            extracted, events = _parse_provider_body(body)
        post.update(extracted=extracted.model_dump(mode='json'), normalization_events=events, status='materializing', receipt_id=receipt_id)
        self.save('post_extractions', post); self.materialize(post, source, extracted, receipt_id)
        post.update(status='complete', unit_count=len(extracted.reviews), updated_at=now()); self.save('post_extractions', post)
        item.update(status='complete' if extracted.reviews else 'no_reviews', updated_at=now()); item.pop('error', None)
        self.save('extraction_run_items', item); return item['status']

    def run(self, client, run_id, workers=4, max_cost_usd=None):
        if workers < 1: raise ValueError('workers must be positive')
        run = self.runs[run_id]
        if not run.get('manifest_complete'): raise ValueError('Incomplete run manifest')
        expected = digest({'extractor': fingerprint(run['model']), 'reuse_from_run': run.get('reuse_from_run'),
                           'forced_run': run_id if run.get('force_extract') else None})
        if run.get('fingerprint') != expected:
            raise ValueError('Run prompt, model, or schema changed; do not resume under this run ID')
        if max_cost_usd is not None and run['model'] not in PRICE_PER_MILLION.get('structured_outputs', {}):
            raise ValueError('Cannot enforce a cost limit without configured pricing')
        post_ids = {x.get('post_extraction_id') for (rid, _), x in self.items.items() if rid == run_id}
        spent = sum((r.get('metrics', {}).get('estimated_cost_usd') or 0) for r in self.data['request_receipts'].values() if r.get('run_id') in (None, run_id) and r.get('post_extraction_id') in post_ids)
        seen = set(self.data['request_receipts']); processed = 0; batch_no = 0
        pending = sorted((row for (rid, _), row in self.items.items() if rid == run_id and row.get('status') in ('pending', 'processing')), key=lambda x: str(x['_id']))
        def work(item):
            item['status'] = 'processing'; self.save('extraction_run_items', item)
            for attempt in range(3):
                try: return self.extract(client, run, item)
                except Exception as exc:
                    transient = getattr(exc, 'status_code', None) in (408, 409, 429, 500, 502, 503, 504) or type(exc).__name__ in ('APIConnectionError', 'APITimeoutError')
                    item.setdefault('attempts', []).append({'at': now(), 'error': f'{type(exc).__name__}: {exc}', 'usage_unknown': True})
                    self.save('extraction_run_items', item)
                    if transient and attempt < 2: time.sleep(0.5 * 2**attempt); continue
                    item.update(status='error', error=f'{type(exc).__name__}: {exc}'); self.save('extraction_run_items', item)
                    return 'error: ' + item['error']
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            while pending and (max_cost_usd is None or spent < max_cost_usd):
                batch, pending = pending[:workers], pending[workers:]; batch_no += 1
                futures = {pool.submit(work, item): item for item in batch}
                for future in concurrent.futures.as_completed(futures):
                    item = futures[future]; status = future.result()
                    for receipt in self.receipts.get(item.get('post_extraction_id'), []):
                        if str(receipt['_id']) not in seen:
                            if receipt.get('run_id') in (None, run_id): spent += receipt.get('metrics', {}).get('estimated_cost_usd') or 0
                            seen.add(str(receipt['_id']))
                    processed += 1; print(f"[{processed}] {item['review_id']}: {status}; estimated run cost ${spent:.4f}", flush=True)
                print(f'Batch {batch_no} complete: {processed} posts this session; estimated run cost ${spent:.4f}', flush=True)
        return dict(Counter(row['status'] for (rid, _), row in self.items.items() if rid == run_id))

    def rebuild_profiles(self, run_id):
        run = self.runs[run_id]; grouped = defaultdict(list)
        for (rid, _), item in self.items.items():
            if rid != run_id or item.get('status') != 'complete': continue
            doc = self.data['submissions'].get(str(item['source_id'])); source = source_from_submission(doc) if doc else None
            if not source or source_digest(source) != item['source_hash']: continue
            for unit in self.units.get(item.get('post_extraction_id'), []):
                identity = self.identities.get(unit['_id']); evidence = self.evidence.get(unit['_id'])
                if unit.get('attribution_status') == 'clear' and identity and identity.get('status') == 'resolved' and identity.get('whiskey_id') and evidence:
                    grouped[identity['whiskey_id']].append((unit, evidence))
        for profile in list(self.data['whiskey_sensory_profiles'].values()):
            if profile.get('schema_version') == VERSION and profile.get('run_id') == run_id:
                profile['stale'] = True; self.save('whiskey_sensory_profiles', profile)
        count = 0
        for whiskey_id, rows in grouped.items():
            counts = Counter(u['source_post_id'] for u, _ in rows); rows = [(u,e) for u,e in rows if counts[u['source_post_id']] == 1]
            if not rows: continue
            records = [StructuredReviewEvidence(review_id=u['_id'], source_hash=e['source_hash'], model=e['model'], ontology_version=e['ontology_version'],
                extractor_version=VERSION, prompt_schema_hash=e['fingerprint'], observations=e['observations'], core_axes=e['core_axes'],
                phases_described=e['phases_described'], family_enrichments=e.get('family_enrichments', []), status='complete') for u,e in rows]
            mentions = aggregate_mentions(records); families = {f.value for f in FlavorFamily}
            input_hash = digest(sorted((r.review_id, r.model_dump(mode='json')) for r in records))
            key = {'whiskey_id': whiskey_id, 'model': run['model'], 'question_set': run['fingerprint'], 'aggregation_version': 'mention-rates-v2', 'input_hash': input_hash, 'schema_version': VERSION}
            row = {'_id': digest(key), **key, 'run_id': run_id, 'ontology_version': ONTOLOGY_VERSION, 'review_count': len(records),
                   'evidence_ids': [u['_id'] for u,e in rows], 'concepts': [x.model_dump(mode='json') for x in mentions if x.concept_id.value not in families],
                   'families': [x.model_dump(mode='json') for x in mentions if x.concept_id.value in families], 'axes': [x.model_dump(mode='json') for x in aggregate_axes(records)],
                   'tags': threshold_tags(mentions), 'tag_threshold': 0.5, 'tag_threshold_status': 'provisional',
                   'family_probability_summaries': [x.model_dump(mode='json') for x in aggregate_family_probabilities(records)], 'stale': False, 'updated_at': now()}
            self.save('whiskey_sensory_profiles', row); count += 1
        return count

    def report(self, run_id):
        items = [x for (rid, _), x in self.items.items() if rid == run_id]; posts = {x.get('post_extraction_id') for x in items}
        units = [u for pid in posts for u in self.units.get(pid, [])]; receipts = [r for pid in posts for r in self.receipts.get(pid, [])]
        complete_posts = [self.data['post_extractions'][pid] for pid in posts if pid in self.data['post_extractions'] and self.data['post_extractions'][pid].get('status') == 'complete']
        decisions = [request for unit in units for enrichment in self.evidence.get(unit['_id'], {}).get('family_enrichments', []) for request in enrichment.get('requests', [])]
        import statistics
        durations = sorted(r.get('metrics', {}).get('walltime_ms') for r in receipts if r.get('metrics', {}).get('walltime_ms') is not None)
        return {'run_id': run_id, 'schema_version': VERSION, 'source_posts': len(items), 'post_status': dict(Counter(x['status'] for x in items)),
                'units': len(units), 'attribution_status': dict(Counter(x['attribution_status'] for x in units)),
                'identity_status': dict(Counter(self.identities.get(x['_id'], {}).get('status', 'missing') for x in units)),
                'units_per_post': dict(Counter(str(p.get('unit_count', 0)) for p in complete_posts)),
                'zero_review_posts': [p['source_post_id'] for p in complete_posts if p.get('unit_count') == 0],
                'reused_posts': sum(bool(p.get('reused_from')) for p in complete_posts),
                'requests': len(receipts), 'estimated_cost_usd': sum(r.get('metrics', {}).get('estimated_cost_usd') or 0 for r in receipts),
                'unknown_price_requests': sum(r.get('metrics', {}).get('estimated_cost_usd') is None for r in receipts),
                'unattributed_receipt_cost_usd': sum(r.get('metrics', {}).get('estimated_cost_usd') or 0 for r in receipts if not r.get('run_id')),
                'structured_request_walltime_ms': sum(r.get('metrics', {}).get('walltime_ms') or 0 for r in receipts),
                'cached_input_tokens': sum(r.get('metrics', {}).get('cached_input_tokens') or 0 for r in receipts),
                'median_request_ms': statistics.median(durations) if durations else None,
                'p95_request_ms': durations[min(len(durations)-1, int(0.95 * len(durations)))] if durations else None,
                'decisions_requests': len(decisions), 'decisions_estimated_cost_usd': sum(d.get('estimated_cost_usd') or 0 for d in decisions),
                'decisions_unknown_price_requests': sum(d.get('estimated_cost_usd') is None for d in decisions),
                'incurred_by_this_run_usd': sum(r.get('metrics', {}).get('estimated_cost_usd') or 0 for r in receipts if r.get('run_id') == run_id),
                'input_tokens': sum(r.get('metrics', {}).get('input_tokens') or 0 for r in receipts), 'output_tokens': sum(r.get('metrics', {}).get('output_tokens') or 0 for r in receipts),
                'examples': [{'source_post_id': p['source_post_id'], 'unit_count': p.get('unit_count'),
                              'products': [u['product_label'] for u in self.units.get(p['_id'], [])]} for p in complete_posts[:20]],
                'review_queue': [{'review_unit_id': u['_id'], 'source_post_id': u['source_post_id'], 'product_label': u['product_label'],
                                  'attribution_status': u['attribution_status'], 'identity_status': self.identities.get(u['_id'], {}).get('status', 'missing'),
                                  'reasons': u.get('review_reasons', []) + ([self.identities[u['_id']]['reason']] if self.identities.get(u['_id'], {}).get('reason') else [])}
                                 for u in units if u['attribution_status'] != 'clear' or self.identities.get(u['_id'], {}).get('status') != 'resolved']}
