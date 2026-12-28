# App catalog bundle v1

The future `app/` subfolder consumes a generated bundle from
`data/app_bundle/v1/` (ignored by Git). This slice creates no app. Export from the
published collection, or inject a read-only collection path:

```bash
python3 scripts/export_app_bundle.py \
  --database data/whisky_collection.sqlite \
  --output data/app_bundle/v1 \
  --generated-at 2026-12-27T00:00:00Z
```

An output directory must be new. Nothing is written to the source database, and
the exporter uses one read-only SQLite snapshot. No network, models, MongoDB,
catalog decisions, or schema migrations run. `--run-id` selects the published
run (default `whiskey-full-multi-v2`). Unassigned/provisional tastings and
expressions without assigned active tastings are excluded. Retired tasting IDs
in `review_redirect` do not contribute.

The directory contains two UTF-8 JSON files, with stable key and record ordering:

| File/field | Contract |
| --- | --- |
| `ontology.json` | `ontology_version` and sorted `concepts`, generated from `src/whiskey_tasting_ontology.py`, including IDs, labels, levels, parents, families, aliases and provenance. |
| `bundle.json`: `expressions` | Stable `expression_id`, display name, age status/years, blend flag, producers with roles, curated attributes as lists, and aliases. |
| `aliases` | Alias, optional producer scope, and resolved target expression ID. Redirected expressions' aliases follow the target. |
| `redirects` | Expression `source_id` → final exported `target_id`; cycles and dangling targets fail export. |
| `releases` | Stable `release_id`, expression ID, display name, batch, vintage/bottling years, cask and ABV, nullable where unknown. All releases belonging to exported expressions are retained. |
| `release_redirects` | Empty in v1: the catalog has no release-redirect table. The compatibility check refuses vanished releases until explicit redirects are available; it never guesses a replacement. |
| `fingerprints` | One row per expression and phase (`nose`, `palate`, `finish`), with `phase_review_count` and `concept_counts` (ID, level, rolled-up `count`, `direct_count`). All eight families are present, including zeroes. Nonzero subfamily, descriptor and Other concepts are included. Missing finer concepts mean zero. |
| `ratings` | Per expression **and original scale**: `scale_min`, `scale_max`, `scale_label`, `n`, `mean`, `median`. Scores are converted back from the accepted normalized score to the stated scale; 0–10 and 0–100 are separate. |
| `reviews` | Stable review/expression IDs, reviewer handle as stored, source permalink, nullable release ID, `phases_described`, per-phase `picks`, nullable accepted `rating` with raw score and scale provenance, `quote_excerpt`. |
| `meta` | `bundle_version` (`whisky-app-v1`), `ontology_version`, run ID, whole-catalog logical hash, bundle content hash, counts and `generated_at`. |

Sensory counts are distinct active tastings per phase and concept, including
ancestors once per tasting. Positive and unstated polarity count; negative and
uncertain observations do not become picks or positive counts. A described phase
with no positive picks still contributes to its denominator. An undescribed
phase does not. Rates are `count / phase_review_count`; a zero denominator means
no phase evidence, not a measured zero rate. Picks from a different ontology
version or unknown concept ID fail export instead of drifting from the picker.

Quotes use only the selected tasting's verified source spans, normalize whitespace,
and are capped at 160 characters including an ellipsis. Full posts, extraction
claims and evidence archives are not shipped. Handles are not prefixed with `u/`
by the exporter; consumers can format them and must retain the source link.

`generated_at` defaults to the current UTC time. Supply the same `--generated-at`
for byte-identical exports. `bundle_hash` is SHA-256 of the canonical JSON of
`{"bundle": bundle, "ontology": ontology}`, excluding `generated_at` and
`bundle_hash` from bundle metadata. Canonical JSON is sorted keys, two-space
indentation, UTF-8 without ASCII escaping, no NaN, and one trailing newline.
The catalog logical hash uses the existing catalog hashing function (all persisted
tables and their schema, independent of SQLite page layout).

Every catalog update should compare against the last bundle shipped to users:

```bash
python3 scripts/export_app_bundle.py \
  --database data/whisky_collection.sqlite \
  --previous data/app_bundle/v1 \
  --output data/app_bundle/next \
  --generated-at 2026-12-28T00:00:00Z
```

The command exits nonzero before writing if a formerly exported expression,
release, or historical redirect source no longer resolves to a current exported
ID. `src.catalog.app_bundle.check_compatibility(previous, current)` provides the
same check for build integrations. Omitting `--previous` is appropriate only for
the first bundle, when no earlier user references exist. No compatibility check
can infer missing redirects or repair catalog decisions.

Counts describe export scope, not audited catalog precision. The 90% assignment
coverage and independently labeled 98% precision targets remain catalog work;
the exporter makes neither claim. `pending_units` counts pending unit dispositions,
which are units rather than distinct tastings and must not be conflated with
`tastings_unassigned`.
