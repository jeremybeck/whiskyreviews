# Catalog browse and search

Signed-in home `/` is Discover. Catalog data is awaited before rendering so native
no-JavaScript requests receive visible lists rather than streamed hidden content.
Hydrated native search submissions show loading feedback until the response. Eight chips filter by dominant nose family using
stored rolled counts, highest first and the fixed wheel order for ties. All-zero nose family counts have no dominant family: they remain in the
unfiltered catalog but are excluded from family filters; the whisky hero stays
neutral and makes no dominant-family claim.
Most tasted orders by tasting count descending, then normalized name and id in
Postgres C collation. A–Z orders by the latter two. Each page fetches20rows plus
one light sentinel. Show more navigates to the next bounded page.

`/search?q=` is a native GET form, including without JavaScript. Empty submission
returns to Discover. Input is limited to256characters,8tokens and64characters per
token. Matching uses the existing importer NFKC/lowercase/space-normalization
rule; producer text uses Postgres NFKC/lowercase. Every token must occur in the
normalized name, producer summary or an emitted alias. SQL is parameterized;
strpos treats %, _ and backslash literally. Ranking is exact name, whole-query
name prefix, every token in the name, then alias/producer, with count/name/id ties.
At most25results appear and an extra light row triggers the refine note.

Only after zero SQL hits, a request-local light name list (at most2000names) feeds
bounded edit distance of at most2per token. Numeric or short tokens remain exact;
only name words participate. Results rank by total edit distance, count, name, id.
Wildcards do not receive fuzzy expansion. Nonsense yields the explicit no-match
state. Beyond2000names, this fallback safely refuses rather than expanding work.
No cache, extension, dependency, importer or schema change is introduced.

The shared page pool retains max3connections and existing timeouts. Catalog reads
use a readonly repeatable-read snapshot with local2second statement timeout and
schema-version check. They transfer only id/name-key/count in scan results, then
fetch card/profile for the selected20or25ids in one query. Family-only JSONB
extraction stays in Postgres; review documents are never read for lists. Normal
browse/search takes3data queries; no-hit fuzzy takes4, independent of review count.
No bound on total auth/DNS/request duration is claimed.

Keyset cursors are bounded canonical base64url JSON, with sort/filter/catalog hash
and the count/name/id tuple. They convey position, not authority or a secret.
Invalid, overlong, stale, cross-filter/sort or non-existent anchors restart at the
first page with “The list changed. Starting from the top.” The same bounded SQL
read returns restart metadata, even for an empty filtered list. Reset responses
start at the top rather than applying an obsolete return-scroll hash. Rows on
that restarted page use the canonical first-page return URL (same filter/order,
no invalid cursor), so later whisky-to-list returns restore position normally. A valid existing tuple can select that public-to-the-session page.
Each request has one consistent generation; catalog replacement between requests
may reset the cursor.

Rows reuse option A48px colour-only prints. Accessible row text contains name,
known producer/age only, tasting count and Early read below5tastings. Pooled /5
appears only with ratings and always carries rating N. No region, inferred facts,
social data, personal history or write/save/wishlist action is invented.

Whisky links carry a validated relative from URL restricted to / and /search.
Allowed view parameters and bounded row/scroll hashes survive. A normal native
link carries a row anchor; hydrated clicks capture exact current scroll position.
Return focuses the original row and restores position after fonts settle. No
local storage or per-user state is added. The native input owns its value across
hydration; CSS derives the44pxClear link from its actual nonempty value, including
without scripts. A form readiness attribute lets JS-only browser checks explicitly
await hydration before testing loading feedback. Selected chips use the approved
22percent family tint and family-colour border. Error/not-loaded pages retain the origin;
unknown-id404uses the existing Discover fallback. Historical id redirects and
archive pagination preserve from. Unsafe external or unrelated routes fall back
to Discover.

Approved W3 design377ac5b, frozen Storybook6024. Director23:47Z accepted the timeless
Your tasting notebook · signed-in-name eyebrow instead of the time-of-day fixture
greeting. The approved search icon/hidden submit with type=search and Search-key
hint are retained; clear has a44px target. Existing Georgia/system fonts remain.
No bottom navigation or later-slice features are built.

Verification: npm test with a privately supplied TEST_DATABASE_URL to an owned
DISPOSABLE Postgres runs synthetic matching, ranking, keyset, timeout and read-bound
checks. npm run test:e2e uses only synthetic browser fixtures gated to development.
The opt-in npm run test:catalog-real requires CATALOG_REAL_STRUCTURE=1 plus an
owned disposable DB already loaded through the unchanged catalog:import CLI.
It reports aggregate counts/timings only, checks both complete traversals, every
live id and historical redirects. CATALOG_REAL_REPORT can privately select the
aggregate JSON output path. It neither imports nor touches an owner database.
Local catalog705live rows and6redirect sources account for711metadata rows; missing
legacy source names are not available as aliases unless the exporter emits them.
No source-specific exception is added. Search quality remains limited by those
emitted aliases; no audited precision/coverage claim is made.

Live Render, small-plan performance, real Google sign-in, physical devices and
manual screen readers remain untested. No push/deploy is authorized by this work.
