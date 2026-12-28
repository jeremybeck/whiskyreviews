# Read-only whisky page

`/whisky/[id]` requires the existing invited Google session. The route layout
checks authentication before the loading boundary streams; the page rechecks the
session on navigation, including revoked invitations. Signed-out requests redirect
to sign-in. No new authentication provider or user-write path is added.

The signed-in home links to Lagavulin 16 only when a generic exact-name catalog
lookup resolves uniquely. It uses the catalog name key, never a literal expression
ID. Missing/ambiguous names omit that link. Browse/search remain future work.

## Evidence and states

The hero and fixed eight-family by three-phase wheel use the stored expression
profile. Nose is outside, palate middle, finish inside. Counts and phase-specific
denominators are displayed; subfamily/descriptor bars use stored rolled counts,
not sums of child counts. A tasting may mention several notes. Other/unknown
observations remain separate from the eight-family wheel. Facts are only stated
catalog attributes, age and producer roles. Unknown release fields are omitted;
known batch/year/strength facts accompany the corresponding tasting only.

Accepted Reddit mean/median summaries stay on their original scales, each with
its rating count and scale bounds. Individual ratings use that same original
scale. Display formatting rounds to at most two decimal places; no normalized
score is pooled or presented as an original-scale mean. No friend scores,
recommendations, write/save/wishlist actions or invented bottle strength are shown.

Fewer than five tastings shows an early-read label. Empty catalog, unknown ID,
loading and unavailable states have distinct copy. Errors expose no database
payload, stack, hostname or connection value. Original links allow only HTTPS
Reddit hosts without credentials and open in a new tab with safe rel attributes.
Excerpts are used exactly as exported, with no longer source text fetched.

## Read bounds and continuity

The reader uses a read-only repeatable-read transaction so a concurrent catalog
replacement cannot mix metadata, profile and review generations. It performs four
data queries (metadata/ontology, redirect chain, one expression, one review page),
plus transaction setup/commit. Redirect traversal is one recursive query, at most
64 hops, with a visited-ID loop guard; corruption/depth overflow returns a safe
error. This also prevents a hand-built stored redirect cycle from hanging reads.
No importer/history rule or migration is changed.

At most 11 review docs are fetched: ten display and the eleventh indicates More.
The importer’s ordering key is review ID; the cursor uses that stable ordering
and the indexed expression/key columns. More and First tastings links keep pages
bounded. Cursor/ID inputs longer than256characters are refused before connecting.
Concurrent replacement between separate page navigations can change which
catalog generation a later page sees; each individual response is consistent.

Only the page pool has max3 connections,1.5s acquisition timeout,2s server
statement timeout,2.5s client query timeout and5s idle-transaction timeout. A
failed transaction destroys its client. The reader also sets the2s timeout within
the transaction, supporting injected local pools. Existing auth/health pools and
their inherited query-stall limit are unchanged; these page limits do not promise
an end-to-end request deadline for authentication, multiple statements or DNS.

## Design provenance and verification

Adapted only required pieces from read-only design-system/projects/whisky at
b8b14647bfe78a2f0b4beba3a9ebb30020b208b7: fingerprint ring geometry, family halo/tint,
profile bars, tasting-row hierarchy and the responsive whisky screen. Existing
app tokens and font fallbacks remain; no dependency or image/font fetch added.
Desktop has a sticky hero and evidence column; phone has one column. System dark
mode reuses the existing approved dark token values.

Run npm test with TEST_DATABASE_URL pointing privately to an owned disposable
Postgres to include the real SQL tests. Without it, DB cases are skipped, not
reported as proven. Build, typecheck, test:proxy (with disposable DB) and test:e2e
cover production HTTP and the synthetic browser matrix. Browser fixture injection
requires DRAMMERLY_E2E in nonproduction only; production uses Postgres. Tests and
screenshots contain synthetic names/handles/excerpts only.

`npm run test:page-real` is an opt-in local parity test. It additionally needs
PAGE_REFERENCE_PROFILES, a private numeric reference JSON file made by a read-only
query of the published expression_profile and the exporter’s original-scale
rating summaries. Its schema is documented by tests/whisky-real.test.ts. Use the
unchanged exporter and operator catalog:import CLI against an owned LOCAL database,
never the production connection. Keep exported bundles/references under ignored
data/app_bundle, never Git, test fixtures, screenshots, proof or messages. Record
only aggregate pass/fail and numeric counts. The current parity run verified
Lagavulin16:108tastings/104perphase and Ardbeg10:105/103, all concept counts and
original-scale summaries. This does not establish coverage or audited precision.

Live Render, actual Google sign-in, real-device behavior and performance on the
small production plan are untested in this slice. No push, deploy, external DB
access, Render change, real Render import or Linear write was performed.
