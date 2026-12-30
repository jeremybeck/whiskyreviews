# Read-only whisky page

`/whisky/[id]` requires the existing invited Google session. The route layout
checks authentication before the loading boundary streams; the page rechecks the
session on navigation, including revoked invitations. Signed-out requests redirect
to sign-in. No new authentication provider or user-write path is added.

The signed-in home is Discover, with native GET search, family filters and
bounded list pages. See [catalog browse/search](drammerly-catalog-browse.md).
A validated relative from parameter returns to the same list, filter, page and
scroll position; tasting pagination preserves it. Lower evidence/archive sections
are omitted when their corresponding data is absent.

## Evidence and states

The hero and fixed eight-family by three-phase wheel use the stored expression
profile. Nose is outside, palate middle, finish inside. Counts and phase-specific
denominators are displayed in the breakdown; the clean header omits caption and phase totals. Family/group bars and descriptor tag counts use stored rolled counts,
not sums of child counts. A tasting may mention several notes. Other/unknown
observations remain separate from the eight-family wheel. Facts are only stated
catalog attributes, age and producer roles. Unknown release fields are omitted;
known batch/year/strength facts accompany the corresponding tasting only.

The hero presents one accepted archive rating on /5, with its accepted-rating count.
It weights each explicitly known scale aggregate by n after linear normalization:
Σ n × ((mean − minimum) / (maximum − minimum) × 5) / Σ n. The pure pool returns
an unrounded value; only presentation rounds half up to one decimal. Decimal
fractions avoid binary tie-rounding quirks. Empty ratings show No ratings yet;
one uses based on 1 rating. Invalid bounds, means or counts fail in the loader
rather than rendering a number. Friends' scores are not included.

Stored/exported summaries and each tasting's score retain their original scales.
No exporter, importer, schema, catalog query or source rating is changed. The
pooled header deliberately replaces the earlier per-scale mean/median block,
under Jeremy's slice2f authorization; it is not presented as an original-scale mean.
No recommendations, write/save/wishlist actions or invented bottle strength are shown.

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

## Readability revision — option A (slice2d)

Approved design source: frozen1bbd11704b4490cc80693704879816c9552ccb3b. At the initial port, design HEAD a29baced differed only in approval/plan prose.
Always use the frozen source for comparison; later promoted stories can change.

The labelled wheel replaces opacity-based family colouring. Only the top three
families per phase with at least25%of that phase’s tastings use flat family hue
and an ink edge. Ties keep the fixed wheel order. All other cells are neutral grey
scaled by mention rate. The finish ring is larger. The single explanatory caption
and each phase’s denominator sit below the print. Around it,64by44pxminimum family
buttons give a keyboard/touch path; individual cells select their own phase.

Inside the glass now starts Nose, ranks positive family counts and closes all
panels initially. Exactly one family panel can be open. Real buttons expose
aria-expanded and aria-controls; Enter/Space toggle the panel. A phase switch
closes it. Selecting a print cell/name switches phase, opens the matching positive
family and scrolls/focuses its row button. A zero-count selection opens no row and
announces that the family was not mentioned. Zero families appear in one closing
sentence. Groups and tags stay under their recorded parents with stored counts;
no sums or score conversions. When the selected phase has fewer than five tastings,
counts remain and all family/group bars disappear. Other/unknown stays separate.
The obsolete chips,all-phase count table and old flat detailed list are removed.
There was no separate drill-down sheet in the app to retain.

This change uses the same fetched data; SQL reader,snapshot,review page bounds,
2secondpage timeout,authentication,importer and migrations are unchanged. Plain
accessible disclosure is used because BaseUI is not an app dependency; no new
package is added. Existing rating/tasting paths stay unchanged. Tests cover the
called-out cutoff,ties,zero/early states,keyboard,single-open state and print linkage,
and extend the local-only profile parity test to family ranking and tag parentage.

Family-specific Other concepts (ontology level other with a non-null family)
remain visible as plain lines inside that family's open panel: the stored label
as-is, then a middle dot and N of D. No extra Other prefix, invented subgroup,
bar or sum is added. Null-family Other/unknown stays in its separate disclosure.
This fidelity correction was authorized by the Director at22:11Z on28December,
qitem-20261228221109-2ed7502db5361e74; it fills an ontology case absent from the
original story data model. The parity test now accounts for every positive note
level, including the12family-specific Other pairs across the two reference bottles.

Director22:17Z confirmed that the built header order matches the approved source
for this slice: eyebrow,name,print,caption,phase totals,selection feedback,descriptors
and the existing nose/evidence lines. Write a tasting and Saved/Wishlist remain
later W5/W7 work and must not be added in2d. Do not use promoted a31e302 main06
header order as the acceptance reference.


## Fingerprint guide (slice 2e)

Signed-in readers can open `/fingerprint-guide` from the whisky page's back-button row. Its example is explicitly marked SAMPLE DATA / ILLUSTRATIVE NUMBERS; counts are synthetic, with no catalog reads or new store. The three selectable lessons explain families, rings and called-out cells. Family buttons and cells open ontology explanations; fine-pointer hover also opens them. The nonmodal labelled dialog stays below the print/caption in the print column at both viewport sizes, so it cannot cover lesson text. Escape and the close button restore focus to the family button; an outside press dismisses it.

Source: design-system `a89a1ec327324e51c1fdbb01ec0de85ae2d30e4f`, screen 15 and the screen 06 entry story. Family copy is ported from its small data file and checked against the canonical Python ontology by an offline test; Python is not used by the page. Base UI is absent from this app, so the guide uses native buttons and an inline dialog without a new dependency. Optional print highlighting, hover and label rendering are off by default; existing whisky print markup is preserved.

Got it returns to the local whisky URL supplied by the entry, preserving pagination and anchor. Direct or invalid return targets fall back to Home. No automatic first visit, Skip, local-storage key or Me entry is included: those await First open and Me in later slices. The guide does not change auth, catalog queries, snapshot bounds or the two-second page timeout.


Guide R2 (Director decision qitem-20261229025349-4e58c3d7) restores the exact approved illustrative phase/family counts from a89a1ec. Fine-pointer hover previews a family; clicking pins it, leaving keeps it open, and a second click closes it. Close, outside press and Escape dismiss a pinned dialog. A deliberate click or keyboard opening reveals the below-caption desktop dialog with nearest-edge scrolling; hover alone does not force desktop scrolling. Phone opening still aligns the print column so the whole print stays visible. The existing Georgia/system fonts and entry-link typography remain accepted differences from the design specimens.


## Clean header and shared print (slice 2f)

Source: approved main06 at design-system de82fb765ddc158b222ecc046acacbe46bb16d33.
Order is facts/name, named print without explanatory caption/totals, existing
flavour words and underlined sensory count, then the /5 rating and accepted-rating
count. There is no empty What people think section while friend data is absent.
Write/Saved/Wishlist remain hidden until their slices exist. The guide keeps its
explanatory caption/totals. The same optionA component renders all built prints;
large prints carry names and sizes64orbelow are colour-only. Sign-in uses a compact
named layout whose full block is no taller than the prior illustration. Tests
compare the Google-button position with the prior geometry at short phone heights.

After a family tap, the breakdown carries a sticky short family/phase/count line
and Back to fingerprint link, with focus on the expanded family button. This keeps
the selection and return route visible after scrolling. The print itself remains
keyboard-operable and the source-scale tasting rows are unchanged. A future
Write-a-tasting slice must verify safe bottom clearance/sticky reachability on
short phones; no dead action is added now. Desktop720high scrolling remains an
accepted design trade-off.

The aggregate-only local bundle report records the input hash, denominator and
numeric rating/count histograms. It checks the pure loader projection against
independent Decimal arithmetic without importing the real bundle or querying the
owner's database. Six catalog expressions are absent from the available705-row
export; do not describe that histogram as covering all711catalog expressions.
