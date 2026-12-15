# Product and Sensory Ontologies

[Whiskey Recommender milestone in Linear](https://linear.app/intellectual-jam/project/whiskey-recommender-ef2b3ff3fca0/overview#milestone-1aeb5df4-fec4-45f0-b4ff-bb0d85a33444)

**First working result** — Look up Lagavulin 16 and return one row per tasting with reviewer, score and scale when available, phase-specific observations and original links. Include tastings without a known release. Keep Distillers Edition separate.

Build a local SQLite collection from the saved `whiskey-full-multi-v2` run. Preserve the local JSON and raw response archive. Keep the existing MongoDB and Streamlit application running unchanged. This milestone ends with a validated dataset and query interface. Serving recommendations and rerunning extraction are separate work.

## Build sequence

Each numbered step is sized as a reviewable change. Start with a small fixture and carry it through every step before processing the full archive.

### 1. Capture a reproducible baseline

- Inventory the branch's untracked modules and tests. Verify a clean checkout can run the offline tests once the implementation files are committed. Keep generated databases, reports and source data out of Git. Verify backups of both local data directories.
- Add a read-only audit command under `scripts/`. Use [LocalStore](../src/local_store.py) to decode BSON values. Record run ID, model, fingerprint, ontology version, source hashes and counts by status. Account for records outside the selected run.
- Reproduce the baseline of 30,994 run items, 45,367 extracted units and 27,289 default expression contributions. The 19,900 distinct expression, submission ID, title and text combinations flag possible repeats. They are **not** a target row count.

**Pass when** every difference from the saved reports has a reason and the audit leaves input hashes unchanged.

### 2. Establish review identity and SQLite import

Add migrations and an importer under `src/catalog/`. Enable foreign keys on each connection. Import into a temporary database in a transaction and keep the previous build until validation passes.

| Record | Identity and relationships |
| --- | --- |
| Source post | Platform and submission ID. Preserve permalink and author. |
| Source content | Post, body or comment locator, text hash and revision. Keep distinct comments and edits. |
| Archive record | Original UUID, raw product label, reviewer, date, rating and link. Retain every row. |
| Extracted unit | Existing unit ID, extraction ID, content version, verified spans, attribution and original facts. |
| Review | Durable tasting ID and reviewer. A mapping table links all supporting units and records to this review. |

Group repeated imports by underlying content. Compare verified spans and product evidence within a group. Collapse only equivalent tastings. Prefer clear, current evidence with verified sections and use a deterministic tie-breaker. Queue conflicting, overlapping or unclear matches. Never merge on title, post ID, ordinal or expression alone.

**Pass when** a synthetic comparison imported twice with two products yields two reviews, four supporting units and all archive rows. Separate comments and explicit re-tastings survive. Reimporting the same run adds zero reviews.

### 3. Build the product catalog

- Use [expression groups](../src/identity_expressions.py) and producer candidates to seed a review queue. Start with the highest-volume groups after deduplication. Persist approved IDs, aliases, merges and corrections in a separate versioned decision log that survives rebuilding SQLite.
- Model producers with distiller, bottler and owner roles. Give each expression a durable ID. Link optional releases by expression with batch, vintage, bottling year, cask and ABV when known. Require any assigned release to belong to the assigned expression. Preserve legacy whiskey IDs in a crosswalk.
- Separate origin, region, designation, style, grain, maturation and age status. Store extracted claims alongside curated facts. Keep unknown, explicit negatives and Other distinct. Review region-only conflicts first, starting with Talisker and Highland Park. Retain unresolved geography where appropriate.
- Preview each decision with affected reviews, evidence and conflicts. Reuse [journal](../src/identity_journal.py) safeguards for stale inputs and rollback. Recompute affected profiles after changes.

**Pass when** punctuation variants of Distillers Edition resolve together after approval, standard Lagavulin 16 stays separate, and renaming an alias preserves existing IDs. Reject cross-expression release assignments.

### 4. Attribute ratings to individual tastings

Match archive rows within the source content using the reviewer and product label, approved aliases and any distinguishing release facts. Keep raw score, scale, provenance and match method. Normalize only known scales. Retain decimals and zero. Allow multiple source claims but at most one accepted rating per review. Queue ties, contradictory scores and unknown scales.

**Pass when** two different scores in a comparison attach to the correct products even if extraction order reverses. A single ambiguous score contributes to neither average. Every accepted score links to its archive evidence.

### 5. Version sensory evidence and rebuild profiles

This work can start after step 2. Integrate with the catalog and ratings after steps 3 and 4.

- Import the [concept hierarchy](../src/whiskey_tasting_ontology.py) with version, parent, aliases and explicit mappings for retired IDs. Check for cycles and unmapped concepts. Retain original IDs.
- Link observations to review, evidence record, phase and concept. Support optional phrase spans, polarity and stated intensity. Preserve missing values for historical evidence. Keep review-level spans distinct from phrase-level evidence. Exclude explicit negations from positive counts.
- Adapt [aggregation](../src/corpus_aggregation.py) and [profile building](../src/expression_profiles.py) to consume accepted review IDs. Count each concept and ancestor once per review and phase. Store direct and rolled-up counts, phase denominators, axis coverage, distinct reviewers and rating distributions. Keep provisional identities separately queryable.

**Pass when** two smoke mentions count once, an undescribed finish stays out of its denominator, and two related child concepts count once toward their shared parent. A review with no rating still contributes sensory evidence.

### 6. Validate and publish the local collection

Provide a single offline rebuild command, a quality report and a documented expression lookup. Aggregate ratings and observations independently before joining so multiple notes cannot multiply ratings.

| Check | Acceptance |
| --- | --- |
| Import accounting | Each input unit maps to a review or a documented exclusion or pending reason. All accepted ratings and observations have source links. |
| Deduplication | No known duplicate contributions. Inspect large count changes and sample both collapsed and retained comparisons. |
| Catalog coverage | Proposed target of 90% of distinct clear reviews assigned to an approved expression. Include unresolved clear reviews in the denominator. |
| Match precision | Proposed target of 98% correct in a seeded random audit of 200 assigned reviews. Record sample size, errors and uncertainty. Audit difficult cases separately. |
| Reproducibility | Two builds from identical inputs and decisions have matching sorted logical exports. Foreign key and integrity checks pass. No model calls. |
| User query | Lagavulin 16 returns the expected tastings and evidence. Compare Ardbeg 10 and Glenfiddich 12 before and after cleanup and explain the count changes. |

Publish the validated file as `data/whisky_collection.sqlite` only after the integrity checks pass. Retain the previous file for rollback. Report unresolved cases and target shortfalls without relaxing identity rules to raise coverage.

## Run the baseline audit

Install the repo requirements and pytest in a Python 3.11 environment. The audit reads the local JSON snapshot. A clean checkout also needs the extraction modules and tests from the current working tree, including `src/local_store.py` and `src/multi_review_pipeline.py`, which were untracked when the baseline was recorded. Use the synthetic fixture tests without the corpus.

```bash
python3 scripts/audit_whiskey_catalog.py --run-id whiskey-full-multi-v2 \
  --expression-report data/local_store/reports/expression-profiles.json \
  --output /tmp/whiskey-catalog-audit.json
python3 -m pytest -q tests
```

Use a new output path for each run. Compare the sorted source and collection hashes across runs. The saved run contains 30,994 items and 45,367 units. The saved profile contains 27,289 contributions and 19,900 distinct expression and source combinations. The audit found 68 units and 19 extractions outside the selected run.

Keep verified copies of both `data/local_store/` and `data/raw_response_archive/`. Check a backup by comparing file counts and content hashes to a quiescent source snapshot, then restore and read a sample into a separate directory. Local directory presence alone cannot verify a backup.

SQLite clients should use `src.catalog.database.connect` to enable foreign keys and `migrate` before writes. Migrations take a caller-owned connection and commit schema and version changes together. Open published databases with `read_only=True` for queries.

## Stage reviews and preview matches

Use a disposable SQLite path until the publication command is available.

```bash
python3 scripts/stage_whiskey_catalog.py --run-id whiskey-full-multi-v2 \
  --archive data/Reddit_Whisky_Network_Review_Archive_20190424_wuuid.csv \
  --database /tmp/whiskey-staging.sqlite --resolve-tastings
python3 scripts/preview_whiskey_catalog.py --run-id whiskey-full-multi-v2 \
  --database /tmp/whiskey-staging.sqlite --output /tmp/whiskey-match-preview.json
```

The archive and saved extraction use different UUIDs. The importer preserves both and looks for a unique exact combination of post ID, reviewer and product when a UUID does not resolve. It records the method so rating attribution can audit the link. A link to an individual comment requires evidence for that comment ID. The historical collector saved the text of the oldest top-level comment. Its relative location and revision hash allow deduplication within the captured text even when we only have a post permalink.

### Implementation checkpoint

- **INT-44** — Both full audits produced identical output. The branch still needs its untracked dependencies committed for a clean checkout. Backup equivalence remains unverified. Linear was updated to In Progress.
- **INT-45 and INT-46** — SQLite constraints, atomic migrations and offline import are implemented. The full staging database passed foreign-key checks with 45,367 units, 45,367 evidence records and 31,230 archive rows. The importer reported 1,412 ambiguous archive comment links, 1,239 unmatched archive rows and 416 ambiguous archive crosswalks.
- **INT-47** — The full resolver produced 22,403 tastings from 25,416 linked units. The 19,951 pending units consist of 10,051 overlapping product spans, 5,465 conflicts at identical spans and 4,435 unclear attributions. Audit those groups before broadening the rules.
- **INT-48 and INT-49** — The schema and typed repository enforce product and release constraints. The read-only preview generates expression candidates and flags region conflicts. The curated decision log and seeded catalog remain necessary for a run with approved assignments.

Linear's connector required reauthentication, and the desktop renderer stopped loading after the INT-44 status change. Results for the subsequent issues are recorded here pending synchronization.

## Replay decisions and rebuild the collection

The decision journal is the source of truth for catalog edits. Each approved batch records the reviewer, reason, affected rows, source fingerprints and the before and after state hashes. The reviewed preview must still match when applying it. Reapply with the same operation ID to recover from an interrupted command. Reverse later batches before reversing an older batch. Keep the journal with the source backup.

The historical journal for the initial import is `data/catalog_reports/collection-decisions.json`. It contains the reviewed actions from `catalog/seed_actions.json` plus 314 assignments. The assignments require an exact normalized expression label and compatible producer. The three age-stated expressions also require the stated age. The journal records Codex as the reviewer for those seed decisions. A separate seeded precision audit remains open.

```bash
python3 scripts/edit_whiskey_catalog.py --database /tmp/whiskey-staging.sqlite preview catalog/seed_actions.json > /tmp/whiskey-decision-preview.json
python3 scripts/edit_whiskey_catalog.py --database /tmp/whiskey-staging.sqlite apply /tmp/whiskey-decision-preview.json /tmp/new-whiskey-decisions.json --operation-id seed-products-v1 --reviewer "Reviewer name" --reason "Reviewed benchmark identity definitions"

python3 scripts/build_whiskey_catalog.py \
  --archive data/Reddit_Whisky_Network_Review_Archive_20190424_wuuid.csv \
  --journal data/catalog_reports/collection-decisions-v30.json \
  --labels data/catalog_reports/precision-labels-v27.json \
  --report data/catalog_reports/quality-next.json

python3 scripts/lookup_whiskey_catalog.py "Lagavulin 16"
python3 scripts/inspect_whiskey_quality.py \
  --historical-profile data/local_store/reports/expression-profiles.json \
  --output data/catalog_reports/benchmark-next.json
```

Use fresh report paths. For a reproducibility check, pass `--compare-report` with the report from a build that used the same code, source and journal. When a publication replaces a valid database, the previous file is retained as `data/whisky_collection.sqlite.previous`. To roll back a publication, first verify the previous database with the inspection command using `--database data/whisky_collection.sqlite.previous`. Close any writable clients before replacing the current file with the verified copy.

For each sensory concept and phase, `mention_rate` divides the number of assigned reviews mentioning that concept (including descendants) by the number of assigned reviews describing that phase in the same ontology version. `overall_rate` uses the same numerator divided by all assigned reviews for the expression. Duplicate mentions within a review count once.

### First published collection

The structural checks passed for the full corpus. The build materialized 22,403 sensory records and 293,544 observations. It accepted 480 ratings with supported scales and queued 30,617 claims. The archive mixes scoring systems, so a bare numeric value without scale evidence stays pending.

| Expression | Historical profile units | Distinct linked tastings from those units | Published assignments |
| --- | ---: | ---: | ---: |
| Lagavulin 16 | 182 | 118 | 111 |
| Ardbeg 10 | 198 | 121 | 110 |
| Glenfiddich 12 | 167 | 92 | 92 |

The historical counts use exact normalized product and age matches in the saved profiles. The published counts reflect duplicate collapse, pending overlaps or conflicting titles, and the scope of the reviewed assignment journal. A published assignment can also come from a distinct review that was outside the old profile. The Lagavulin 16 lookup returns 111 individual reviews, four accepted ratings, 1,344 observations and links to original posts. All 111 release IDs are unknown.

The seed covers at most 1.4% of the distinct clear tastings. The lower bound is 0.83% when every unresolved clear unit is counted separately. The proposed coverage target is 90%. The quality report contains a seeded 200-review sample with zero independent audit labels so far. It reports precision as unavailable.

The Linear desktop app recovered on relaunch. INT-44 contains the baseline results and remains In Progress. INT-45, INT-46 and INT-48 are Done. INT-47 and INT-49 through INT-54 contain their implementation results and are In Review.

INT-55 and INT-56 are In Review with full-corpus validation and publication results. Both full builds produced the logical hash `7bae2296742d96ac8319d2929a874ef4948f21c104d23c72753cb068655f384e` and byte-identical quality reports. The second publication retained the previous SQLite file. The seeded precision audit, open coverage work and verification of independent source backups remain outstanding.

### Expanded catalog and source recovery

The v3 publication used `data/catalog_reports/collection-decisions-v3.json`. It contains 44 expressions and 1,934 reviewed assignments. The resolver accepted 23,157 tastings and left 17,721 units pending. It can resolve disagreements over extraction boundaries when the captured text contains a unique matching product heading. It quarantines the same captured first comment when the archive associates it with multiple reviewers, even if extraction chose different spans. The v3 journal drops 32 assignments on that evidence and preserves the preceding journal for comparison.

The region corrections for Talisker and Highland Park use the [Scotch Whisky Association distillery map](https://www.scotch-whisky.org.uk/media/2492/big-map-of-scotch-whisky-scotch-whisky-association-2025.pdf), [Talisker distillery information](https://www.malts.com/en-gb/talisker/visit) and [Highland Park distillery information](https://www.highlandparkwhisky.com/brand-story/distillery). The extracted regional claims remain available alongside these decisions.

The first-pass seeded product review found explicit expression support for 198 of 200 sampled assignments. Two first comments did not contain enough evidence to identify the bottle and were left unlabeled. This check used captured review spans and titles. Reviewer authorship and independent precision remain unverified. The proposed 90% coverage target is still open. The current bounds are 5.31% to 8.35%.

The local recovery archives under `data/catalog_backups/` have separate file counts, manifest hashes and archive hashes. Verification compared 286,564 extraction-store files and 31,012 raw-response files against their source contents and successfully restored and parsed a sample from each. These copies share the workspace filesystem. An isolated source snapshot passed the offline tests, but a checkout from Git still needs the working files tracked and committed.

The v29 check compared the current source contents with those archive-verified manifests, confirmed stable file inventories and verified the compressed archive hashes. It also copied and hash-checked the v29 decision journal. Results are in `data/catalog_backups/verification-v29.json`. These remain same-filesystem copies; an independent off-device backup has not been verified.

To check a new build without replacing the published collection, add `--dry-run`. Use `--compare-report` with a report for the corresponding decision journal to require a matching logical hash.

The v3 lookup returns 104 Lagavulin 16 reviews, 13 accepted ratings and 1,254 sensory observations. Across the full collection, 1,234 rating claims have supported scales. Earlier builds recognized fewer scores because rating labels surrounded by Markdown emphasis were missed. The review benchmark records 100 Ardbeg 10 and 81 Glenfiddich 12 assignments after the stricter provenance checks.

A read-only review of the older whiskey IDs found 62 expression crosswalk proposals supported by at least two distinct current tastings, with 64 single-tasting leads left pending. These links are in `data/catalog_reports/legacy-crosswalk-v3.json` for review. They do not identify a specific release. A verified copy of the v3 decision journal is in `data/catalog_backups/`.

A full v3 dry run matched the published logical hash `c226cac53372c4964e68a0ecad8cafb381cc4ff905e2aee26f5a20951c3b2baf` without replacing the database. The labeled check and schema versions are recorded in `data/catalog_reports/reproducibility-v3.json`. The previous SQLite publication also opened and passed integrity checks when restored to a separate temporary directory.

### Next catalog and legacy crosswalk batch

The v4 decision journal defines 121 expressions and assigns 2,945 tastings. The additional expressions use exact labels and source evidence, including named blends whose distillery is unknown. For new proposals drawn from a captured comment, product evidence must occur in the verified review spans. An unverified parent post title cannot identify a bottle in a reply.

The legacy crosswalk now links 93 archived whiskey IDs at the expression level. Repeated tasting assignments and the archived canonical identity must agree. The 177 remaining leads stay in the review report. No bottling or release was inferred by the crosswalk.

`data/catalog_reports/benchmark-v4.json` retains the seeded product evidence check. It records 199 supported expression labels and one unlabeled case. The labels are a first-pass Codex review and require independent verification. The proposed coverage target remains open.

To review remaining tasting identity conflicts, run the read-only preview against the latest database.

```bash
python3 scripts/preview_pending_whiskey_tastings.py --output data/catalog_reports/pending-tastings-next.json
```

The queue lists exact source URLs, revision hashes, extraction IDs and bounded section previews. It groups shared-comment authorship conflicts and ranks groups by the number of clear units they affect.

The numbered-heading pass accepts common comparison headings such as `REVIEW #62: Product Name` and a trailing declared ABV. It keeps product, edition and bottling words in the match. The full v5 build recovered 351 tastings and linked 1,258 additional extraction units without retiring existing review IDs. It retained 16,463 pending units across 3,231 groups. The latest match preview lists 708 candidates for already curated expressions. Those candidates still need source checks before assignment.

Commit `cc90ebf` passed 158 tests with one skip from a clean Git archive. The archived source contains the implementation and tests. The working data, reports and backups remain local.

A standalone rating fraction in a verified tasting section can substantiate a scale if its numerator matches the archival score. The parser keeps conflicting denominators pending and ignores inline fractions and dates. Build reports record the rating rule version and retain claim-level provenance.

The v6 publication accepted 2,705 ratings, including 1,391 whose denominator appears on a standalone rating line. The v5 publication accepted 1,314 ratings. Lagavulin 16 now returns 104 reviews, 27 supported ratings and 1,254 tasting observations. The v6 database passed SQLite integrity checks with 121 expression profiles, 2,945 assigned tastings and 93 legacy ID links. The published logical hash is `54aadfb5a8973e71a8000e80cd750e72b0875f23f87ccbeac7d55262a4153835`.

### Heading evidence and identified batches

A read-only heading preview checks existing expression candidates for one exact product heading inside the selected review spans. A second recognized product heading, a conflicting bottler, or a contradictory extracted expression keeps the candidate pending. Discovery ranks potential definitions by distinct source posts and reviewers and shows the original headings. It leaves candidate approval to the decision journal.

```bash
python3 scripts/preview_heading_whiskey_assignments.py --output data/catalog_reports/heading-assignments-next.json
python3 scripts/preview_heading_whiskey_assignments.py --discover 250 --output data/catalog_reports/heading-discovery-next.json
python3 scripts/preview_heading_whiskey_assignments.py --batches --output data/catalog_reports/batch-preview-next.json
```

The v7 journal adds 68 curated definitions and 437 assignments. The v8 batch decisions identify 11 Aberlour A’Bunadh tastings from source headings that name the batch and agree with the extracted batch claim. They produce seven batch records with no inferred vintage, bottling date, or ABV. The lookup retains the release ID and includes the known batch fields for each linked tasting.

The v8 seeded check uses 199 first-pass Codex labels. The remaining case is an anonymous reply with tasting text and no explicit bottle identification. Independent verification remains open.

### Archived catalog evidence and provisional lookup

The legacy preview requires a unique archived whiskey ID, compatible distillery, expression and age claims, and a product anchor located inside the captured tasting spans. Competing headings, known near aliases, conflicting facts and numbered releases are queued. A maturation description such as “first-fill bourbon hogshead” remains a source claim. A cask number can identify a bottling and stays out of expression-only approvals.

```bash
python3 scripts/preview_legacy_whiskey_catalog.py --output data/catalog_reports/legacy-expansion-next.json
python3 scripts/lookup_whiskey_catalog.py --provisional "Mystery dram"
```

The v9 publication added 195 expression definitions and 258 assignments. The provisional lookup matches an exact captured label and returns source spans plus the original identity claims. It includes only unassigned tastings and does not feed approved profiles. The v9 integrity check found 19,857 provisional tastings and zero overlap with approved assignments.

The v10 journal adds 173 assignments and 146 expressions after label review. One verified name variant remains an alias of Glenmorangie 18. Each approved assignment still lacks a release unless separate batch evidence establishes one. The 200-case sample includes 199 first-pass source-supported labels and one captured reply with inconclusive bottle identity. Independent verification remains open.

### Profile provenance and numbered release evidence

Each expression profile now records separate fingerprints for its source inputs, assignments, taxonomy and aggregation rules. Direct and rolled-up mention rates use the described-phase denominator for the relevant ontology version. An assignment change invalidates both affected expressions. The replay fixture moves a tasting, rebuilds the profiles and compares their full output with a fresh journal replay.

The numbered-cask scan found 432 review leads that still require individual release review. Two already link to approved expressions and explicitly state the cask or barrel and ABV within a verified section. The v12 journal records Balvenie 12 Single Barrel First Fill cask 12772 and Wild Turkey Kentucky Spirit barrel 2733. It records 2015 for the latter from the stated bottling date and preserves an unknown year for Balvenie.

### Archived review labels and product anchors

Run the read-only proposal against a catalog with ratings materialized. It uses the exact product match from the rating-attribution step to identify the associated archival row, regardless of whether that row has a usable score. The archive row and a product anchor within the captured tasting must agree. A competing active expression, contrary age or distiller evidence, or an explicit release claim leaves the tasting pending. Unknown labels surface as leads for reviewing new definitions and aliases.

```bash
python3 scripts/preview_archive_whiskey_assignments.py --output data/catalog_reports/archive-assignment-next.json
python3 scripts/preview_archive_whiskey_assignments.py --include-batch-leads --output data/catalog_reports/archive-batch-leads-next.json
```

The optional batch queue lists source-and-archive-backed leads separately from assignment proposals. It can show a candidate expression, but includes no executable assignment action: the batch, expression and any release still require review. Conflicting bottlers, vintage, bottling year, multiple-product claims and identified casks remain excluded from this queue.

The v13 journal records 52 reviewed definitions, six aliases and 447 additional expression assignments. The reviews have source offsets, revision hashes and archived row IDs in the proposal report. The assignments carry no release ID. The seeded audit retains 182 previously checked matches and adds 17 checked against the captured tasting text. One first comment remains inconclusive and independent verification is still open.

The v3 rating rule compares archival labels with normalized numbered headings and declared strength suffixes within the same source and reviewer. It preserves edition and bottler words, checks contradictory declared strengths, and requires a unique tasting across both the original and normalized labels. The v14 preview recovered 58 supported scores. Six previously accepted scores returned to the review queue after uncovering two overlapping tasting records for each label. The underlying extraction units and review IDs remain available for deduplication review.

### Reviewed tasting duplicates

Preview an action with `kind: merge_reviews`, the `source_id` to retire, the retained `target_id` and a description of the shared tasting evidence. The action requires the same source revision and reviewer, compatible product facts and contained verified spans. Resolve contradictory product or release assignments before approval. Both original review records and their extraction units remain in the catalog. `review_redirect` records the approved relationship, and `tasting_unit_disposition` resolves each unit to its active tasting while retaining its original review ID. Expression lookup includes the supporting unit IDs. Rebuild ratings, sensory evidence and profiles together after a decision.

The v15 journal records 34 reviewed duplicates, including the double contributions to Ardbeg 10 and Talisker 25. The overlap report retains 24 pairs for further review, including pairs with incompatible claims and one brief passage without enough tasting detail. A clean rebuild replays prior journals against the preserved physical review IDs before applying the redirects.

### Additional catalog entries and batch evidence

The v16 journal adds 53 expressions, ten aliases and 179 assigned tastings. It records Glenlivet 16 Nàdurra batches 1214E, 0314B and 0813Y and Blanton's Original Single Barrel 332. The journal carries the strengths stated in the source and includes a bottling year where the source supports it.

The batch preview accepts an exact product heading with a separate batch declaration inside the verified tasting. The declaration and extracted batch claim must agree. Conflicting declarations stay pending, and existing releases are matched case-insensitively by batch within the expression.

The v17 journal adds 14 reviewed batch releases, linking one tasting to each release. The source can provide strength independently of the batch label. A batch identifier alone supplies no vintage or bottling year.

The v18 journal preserves the 2013 barrel dump date in the Blanton's review evidence and leaves the release's bottling year unknown. It reuses the v17 expression audit because the correction changes only release metadata.

The v19 journal withdraws 16 historical assignments after source review found general preferences, anecdotes or reactions in the anonymous captured replies. Use a `withdraw_assignment` decision with reviewed evidence to return a tasting to provisional lookup and invalidate its former expression profile. The action preserves the original source and has a replayable reversal. The seeded expression assessment uses first-pass Codex labels. Independent precision verification remains open.

### Product headings with strength or price

The v20 resolver recovers exact bottle headings that include strength or price, and standalone product labels followed by tasting evidence. It requires the full heading within the verified spans and retains distinctive product words. Competing headings, incompatible strength claims, overlapping candidates and multi-reviewer source disputes stay pending. Earlier tasting records keep their original review IDs.

The bulleted-heading rule also recognizes source lines shaped like `* **Product, 46%** : tasting notes`. It requires a complete unique label within the captured span, compatible extracted facts and strength, one attributed reviewer, and no overlap with another tasting. Other bulleted product headings within a span prevent attribution even when they have no extraction candidate. The rule does not itself approve a product assignment.

In the full archive, this rule recovered 157 tastings from 389 previously pending extraction units. The v20 journal assigns 62 of these tastings to approved expressions, including 17 new definitions. The other 95 are available as provisional tastings.

The v21 archive preview can use an exact product heading just before the captured notes when the same revision and reviewer match an archival record. Only formatting and labelled metadata may intervene. A second tasting of the same product, competing headings or conflicting stated strengths leave the link pending. The journal adds 40 expression definitions and 219 assignments, including 101 supported by a heading immediately before the notes and seven by annotated headings within the verified spans.

The read-only product match preview also ranks regional disagreements among provisional tastings by distinct review count. Each group retains the original extracted region, the registry suggestion and the contributing review IDs. The largest v21 groups include Highland Park and Talisker. The report preserves these disagreements without changing the underlying expression candidates.

The v22 batch preview uses the same heading checks as the archive matcher. It accepts an explicit batch code on an annotated product heading inside the notes or immediately before them across formatting and labelled metadata. Alphanumeric codes such as `14C27` retain their full identity. A conflict between the new review, an existing release or its linked review claims keeps the proposal pending. The journal adds 13 releases and links 27 tastings. Two Aberlour A’Bunadh batch groups remain pending because the stated strengths disagree.

The v27 journal adds ten named expressions and 20 tasting assignments whose captured headings and notes agree with their archived labels. The source review details are retained in `data/catalog_reports/reviewed-products-v27.json`. No release identity is inferred. The updated seeded audit retains 199 matching first-pass labels and adds one source-reviewed case; independent review remains open.

The v28 journal merges duplicate BenRiach 10 Curiositas and 12 Heredotus Fumosus identities after checking their assigned tasting passages. Three assignments move to the corresponding canonical expressions; the retired expression IDs remain as redirects, and their names remain aliases. The reviewed preview and affected records are saved in `data/catalog_reports/merge-preview-v28.json`.

New expression merges use a `merge_reviewed` action with `source_id`, `target_id`, and `reviewed_review_ids` listing every review currently assigned to either expression. Preview rejects incomplete or duplicate lists and fingerprints each selected review's source revision, extracted claims, product label and sections. Apply and replay reject changed evidence. Historical `merge` actions remain replayable, but cannot be used for new previews.

The v29 journal merges four further reviewed pairs: Wild Turkey Rare Breed with its 116.8-proof name, Glenmorangie Tùsail with its Private Edition name, Deanston Virgin Oak with its finish name, and BenRiach Birnie Moss with its intensely peated name. Their 34 assigned reviews were included in the evidence-bound preview, saved as `data/catalog_reports/merge-preview-v29.json`. Four older IDs remain redirects, with their names retained as aliases.

The v30 journal assigns 15 reviewed batch-bearing tastings to existing expressions. Each captured tasting names the expression and batch, and the archive label corroborates the expression. The batch remains a source claim and no release is inferred. Three other leads remain pending because their selected passages did not clearly substantiate the extracted batch claim. The reviewed evidence is in `data/catalog_reports/reviewed-batch-expressions-v30.json`.

The precision report accepts historical label maps as first-pass results. An independent review uses a JSON object with `labels`, `independent: true`, the named `reviewer`, and the `sample_hash` from the quality report. The hash binds the labels to the sampled assignments and evidence. A changed sample requires a new audit. The precision target remains undetermined until all sampled reviews have labels from an independent review. Earlier reports that show the target met based on first-pass labels should be interpreted as first-pass results.

Run `python3 scripts/prepare_whiskey_precision_audit.py --output data/catalog_reports/independent-audit-next.json` to export source passages and a sample hash for an independent reviewer. The packet omits the assigned product and masks parent titles for captured first comments. Compare the reviewer's identified expressions with the sampled assignments after the blind review, then provide boolean labels in the independent audit object.
