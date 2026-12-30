# Drammerly catalog import — human operation, not yet authorized to run live

Slice 2c-import is a local code candidate. No bundle, database, real import, push,
Render change or deployment has been performed as part of it. Jeremy must authorize
the migration rollout and the real import separately. The catalog contains public
review handles and short quotes; it must stay out of this public Git repository.
The files under app/tests/fixtures are synthetic test data only.

## Contract and deployment order

The importer reads exporter `bundle.json` and `ontology.json` from a private local
folder (default `data/app_bundle/v1` relative to the repository). Run it from
`app/` using `npm run catalog:import -- --bundle "$BUNDLE_DIR" [--dry-run]`.
`DATABASE_URL` comes only from the environment; there is no connection argument.
Never echo it, put it on a command line, commit it or paste it into chat/logs.

The operator needs the app's pinned Node version and `python3`. Python's standard
JSON codec reproduces the exporter hash exactly, including float/int spelling,
negative zero, exponents, large integers and Unicode key sorting. `PYTHON3_REQUIRED`
means the executable is missing; install/use the exporter's local Python environment
before retrying. Normal app startup/requests never execute Python. No Python
pipeline code was changed; a shared synthetic fixture test checks the actual
exporter's hash function against the Node import bridge.

1. After Jeremy authorizes code rollout, deploy migration 002 through the existing
   `npm run db:migrate` pre-deploy command. It creates catalog tables without loading
   data or rewriting accounts/invitations.
2. The app starts with **no catalog row**. Health is HTTP 200 with
   `{"status":"ok","catalog":"not_loaded"}` and the signed-in home says the
   catalog is not loaded yet. Missing data must not deadlock the first deployment.
3. Jeremy performs the temporary access-window procedure below and imports.
4. Health immediately becomes HTTP 200 with `catalog: loaded`, the safe bundle
   hash and catalog schema version. No restart is needed after a successful import.
5. A **loaded** schema-version mismatch fails the startup guard and returns health
   503 if it occurs while running. Unavailable DB or unapplied schema also returns
   a safe non-200 state, with no connection detail. `npm start` runs the guard;
   `npm run dev` is for local development and health still checks each request.

`catalog_schema_version` is an app storage contract (currently 1). Existing
`whisky-app-v1` exporter bundles map to it; if a bundle explicitly supplies a
schema version, unsupported values are refused. `whiskey-tasting-v1` is the
accepted ontology version. Unknown bundle/ontology/schema versions are not guessed.

## Before opening access

- Confirm the selected code version has migration 002 deployed and app health is
  `not_loaded` or is serving the prior matching catalog. This procedure never
  creates schema; `CATALOG_MIGRATION_REQUIRED` means migration must happen first.
- Export locally using the existing Python exporter into a Git-ignored private
  folder; keep the same prior-bundle comparison discipline. Do not copy real data
  into `app/public`, fixtures, a Page, an issue, Git or an agent message.
- Confirm `render.yaml` still has `ipAllowList: []` for `drammerly-db` and
  `DATABASE_URL` uses `fromDatabase.connectionString` for the web service. The
  importer uses the dashboard's external endpoint; the app keeps the internal one.
- Stop planned pushes/Blueprint syncs during the access window. Dashboard edits
  versus Blueprint-sync overwrite behavior is **unverified** and could interrupt
  the window. Do not omit the Blueprint allowlist or commit a temporary entry.

## Temporary import window (Jeremy only)

1. In the Render dashboard, privately check the Mac's current public address and
   add only that address as a /32 entry to this database for the window. Addresses
   change; do not reuse an old one. Never paste it into a commit, doc, test, log,
   screenshot or agent chat. Keep the existing Blueprint file unchanged.
2. Privately obtain the database's external connection value from Render. Non-local
   connections always use TLS with certificate validation; settings that request a
   weaker mode are refused. URL SSL parameters cannot disable verification. Local
   disposable tests are the only non-TLS exception. Custom certificate/key URL
   parameters are intentionally not supported by this small operator CLI. Query
   parameters host, hostaddr and port are refused: the URL authority must name
   the destination used for the TLS decision.
3. In a Bash session without command tracing or session recording, from `app/`:

   ```bash
   set +x
   read -rs DATABASE_URL
   export DATABASE_URL
   npm run catalog:import -- --bundle "$BUNDLE_DIR" --dry-run
   ```

   Enter the value at the silent prompt. Do not use a literal assignment, echo,
   `env`, debug logging or shell tracing. `BUNDLE_DIR` is the private local folder
   selected by Jeremy. A hostname warning means check the external endpoint choice.
4. Inspect only the safe result: bundle hash/version, before/after counts and
   `dry_run`. Every import check runs, but all writes roll back. Refusals identify
   safe offending IDs where possible; do not relax ID rules to make it pass.
5. Only if the dry run and counts are expected and Jeremy has approved the real run:

   ```bash
   npm run catalog:import -- --bundle "$BUNDLE_DIR"
   unset DATABASE_URL
   ```

   Expect `imported`, or `unchanged` for the already-loaded hash. A failure leaves
   the previous catalog and user rows intact. Always unset the variable on failure
   or cancellation as well; then close the access window immediately.
6. Remove the temporary entry in the Render dashboard and confirm the allowlist is
   closed. Never rely on a later Blueprint sync to do cleanup for you.
7. Verify health reports the expected safe hash/count context, the app's internal
   connection still works, and external access from the Mac now fails. If a private
   connection value is needed for that last check, re-enter it silently and unset
   it immediately afterward. Verify another unapproved network cannot connect.
   Do not disclose the value or address while recording results.
8. With the window closed, Jeremy may separately verify how a no-op Blueprint sync
   interacts with the dashboard's list. The behavior is not assumed or tested by
   this implementation. Avoid imports during any such sync test.

Record the safe hash, code version, row counts, outcome and confirmation that the
window is closed. Do not record connection values, addresses, invited-email lists,
raw review documents or credentials. If a connection secret is exposed, rotate it
through Render before continuing; do not send it to an agent for diagnosis.

## Import safety and storage

- One transaction and advisory lock serializes imports. Readers retain committed
  catalog rows until the replacement commits; no partial catalog is published.
- The hash is verified before connecting. Same hash is a no-op after continuity,
  user-reference and count checks; metadata/import time/history are unchanged.
- `catalog_redirect` and `catalog_known_id` are never deleted or rewritten by the
  importer. Their keys include entity kind so expression/release namespaces do not
  collide. Stored historical edges and their first_seen_hash stay byte-identical.
  Incoming bundles may flatten a prior chain: old->A followed by A->B may arrive
  as old->B plus A->B. Each old source must still be present, and resolving it in
  the incoming graph must equal resolving its stored old target in that same
  graph. The original stored edge remains old->A; the new A->B edge is appended.
  Repeated merges work without rewriting history. Missing sources, different
  final entities, loops, dangling targets, lost known IDs and unresolved user
  references still refuse the whole transaction. New chains must terminate at live IDs.
- Every historical expression/release ID must still exist or resolve. User rows
  are read only, and may keep old IDs that follow redirects at read time.
- `USER_REFERENCES` is the single table/column/kind registry. Future user catalog
  ID columns must be named `expression_id`/`release_id` or use those suffixes, and
  must be registered in the same change as their migration. Import introspection
  refuses unregistered/stale entries, even on an otherwise no-op import. JSON-held
  references are not supported by this column registry; add an explicit design
  before putting catalog IDs in user JSON. Do not add FKs from durable user IDs to
  replaceable live catalog rows; redirects/known IDs supply logical continuity.
- Catalog rows hold expression cards/profiles, aliases, releases and review docs.
  Profiles preserve phase denominators and rating summaries on their original
  scales. Ontology document/version is retained in the singleton metadata row.
- Count mismatches roll back catalog rows, new history and metadata together.
  `--dry-run` uses that same path with an unconditional rollback. No account,
  invitation, favorite, tasting or wishlist row is rewritten.

## Offline verification

From `app/`, install locked dependencies with `npm ci`. Run `npm test` with
`TEST_DATABASE_URL` privately pointing to a **disposable local** Postgres to include
all real-DB cases. The tests create/drop only owned temporary schemas. Without
that explicit variable, DB tests are reported skipped. Never point tests at the
owner's `DATABASE_URL` or Render. The installed Docker Postgres image can supply
an isolated temporary DB; stop/remove only the test's own container afterward.

Also run `npm run test:e2e`, `npm run build`, `npm run typecheck`, and (after build,
with the same explicit disposable DB variable) `npm run test:proxy`. The production
proxy test now verifies actual HTTP health transitions from empty to loaded to
mismatch on a running server, in addition to the earlier auth origin checks.
From repo root run `python3 -m pytest -q tests`; the only Python addition is the
shared hash-fixture test. No real bundle, Render access or model/OAuth call is
needed. Synthetic fixtures intentionally exercise Python's JSON numeric spelling.

Live Render allowlist/Blueprint behavior, external TLS to Render, real provisioning,
resource usage on the small paid plan and real corpus import remain unverified.
These human checks are not implied by local tests. No whisky page is delivered in
this slice; that remains 2c-page.

Known inherited pool limit: a stalled query on an already-open connection has no query timeout. Health may wait for transport recovery rather than return an immediate error. Do not interpret a hung probe as confirmation of a successful import; the safe hash must be observed. This limit remains disclosed for independent review.
