# Drammerly sign-in

The mobile app lives in `app/`. Invited friends sign in with Google, see their
stored display name and can sign out. The unauthenticated `GET /api/health`
now includes catalog readiness: empty/loaded is HTTP 200 with `status: ok`, while
schema drift or unavailable storage is non-200. It queries Postgres but not OAuth.
See [catalog import operations](drammerly-catalog-import.md) for bootstrap order.

## Render configuration

- Branch: **`main`** (deploys on merge to main); Blueprint: **`render.yaml`** at repo root.
- Web service `drammerly`, root directory `app`, build `npm ci && npm run build`,
  pre-deploy `npm run db:migrate`, start `npm start`; health `/api/health`.
- Database `drammerly-db`: paid `0.1c-256mb`, the smallest current paid resource
  tier, with 1 GB storage (instead of the larger default); external IP access is
  disabled. It is separate from the read-only research catalog. The web service
  receives its internal connection string from the Blueprint.

Jeremy syncs the Blueprint in Render and enters the prompted values there.
Agents do not need to receive them. The branch auto-deploys on push as authorized;
no agent manually creates a service or triggers a deployment. If a deploy starts
before the database/env are ready, pre-deploy fails and the previous service can
remain in place; sync the Blueprint and supply the values before retrying.

| Variable | Source / use |
| --- | --- |
| `DATABASE_URL` | Blueprint `fromDatabase: drammerly-db`, `connectionString`; do not paste it into Git or chat. |
| `AUTH_SECRET` | Blueprint `generateValue: true`; keep stable to preserve existing sessions. |
| `AUTH_GOOGLE_ID` | Jeremy supplies the Google OAuth web client ID (`sync: false`). |
| `AUTH_GOOGLE_SECRET` | Jeremy supplies the matching OAuth client secret (`sync: false`). |
| `INVITED_EMAILS` | Jeremy supplies a comma-separated list of Google emails for the first seed (`sync: false`). |
| `AUTH_TRUST_HOST` | Blueprint value `true` for the trusted Render proxy. |
| `AUTH_URL` | Blueprint value `https://drammerly.onrender.com`; the canonical public origin, never the `0.0.0.0` bind address. For local work set `http://localhost:3000`. |

Google OAuth web client authorized redirect URI:
`https://drammerly.onrender.com/api/auth/callback/google`.
For local work, also authorize `http://localhost:3000/api/auth/callback/google`.
If Render assigns another name or a custom domain is used, update `AUTH_URL`
and Google’s redirect URI together to that same public origin. `AUTH_TRUST_HOST`
alone is insufficient with this Next.js production server: its request URL can
carry the `0.0.0.0` bind host even when proxy headers name the public host. OAuth consent-screen
test users and the app's invitation list are separate: Google must permit the
account to reach the app callback, and Drammerly must independently invite it.

The official Render JSON Schema is used for local validation. Render CLI/API,
actual Blueprint sync, costs in Jeremy's account, and real Google credentials
have not been exercised by the implementer. `autoDeploy: true` remains as assigned;
current Render docs deprecate it in favor of `autoDeployTrigger: commit`.
References: [Blueprint specification](https://render.com/docs/blueprint-spec),
[Auth.js Google provider](https://authjs.dev/getting-started/providers/google).
The app pins NextAuth v5 (`5.0.0-beta.32`, the available v5 beta), Next.js 16.5.3
and React 19.3.1. The earlier placeholder's Node 24.3.0 pin remains.

## Invitations and stored names

`allowlist` stores lowercase email and `added_at`. The first successful
initialization with a nonempty `INVITED_EMAILS` seeds the table in the same locked
transaction as the schema. A persisted marker prevents later starts from
re-adding people removed through the CLI. Later edits to `INVITED_EMAILS` do not
change an already seeded list; use these Render-shell commands from `app/`:

```bash
npm run allowlist -- list
npm run allowlist -- add friend@example.com
npm run allowlist -- remove friend@example.com
```

Commands validate/normalize addresses, use parameterized SQL and are idempotent.
`list` intentionally prints invited emails; do not paste that output into shared
logs. The CLI does not create users or accept a password. Removal rejects the
next sign-in and every subsequent session read/refresh, including requests made
with an existing session cookie. It does not undo a request already in flight.

On first allowed sign-in, `app_user` stores Google subject ID, normalized email,
and Google display name (email local part if absent). Subsequent logins preserve
an existing display name for a future name-editing feature. No Google access or
refresh tokens are stored. A JWT session lasts at most seven days between refreshes;
its access is checked against Postgres every time it is read, so this is not an
offline authorization cache. Database failures fail closed. The JWT approach avoids
an adapter/session table while retaining invitation revocation on every read.
Auth.js supplies OAuth state/PKCE and CSRF handling; production cookies are Secure,
HttpOnly and SameSite=Lax. Post-login/sign-out destinations are fixed to home, not
caller-controlled external URLs. Error screens reveal no attempted address.

## Local run

Use Node **24.3.0** and local Postgres (17 was tested). From the repo root:

```bash
cd app
npm ci
# Set local DATABASE_URL, AUTH_SECRET, AUTH_GOOGLE_ID, AUTH_GOOGLE_SECRET,
# AUTH_TRUST_HOST=true, AUTH_URL=http://localhost:3000 and INVITED_EMAILS.
npm run db:migrate
npm run dev
```

`app/.env.example` lists names; copy to `.env.local` for Next.js only if convenient.
The Node CLI scripts read process environment, so export those variables before
running migrations or the allowlist CLI. Never use production credentials in tests.
The production commands are `npm run build` and `npm start`. The server binds
`0.0.0.0` and honors `PORT` (3000 by default).

Migrations are in `app/migrations/001_auth.sql`. Initialization takes a
transaction-level advisory lock and commits DDL and seed atomically; concurrent
instances serialize startup. The pre-deploy command runs it, and first auth DB
access repeats the idempotent initialization as a fallback. User data is never
rebuilt from catalog bundles. Later schema changes need new reviewed migrations;
do not modify an applied schema by hand.

## Offline automated checks

```bash
npm test
npm run test:e2e
npm run build
npm run test:proxy
npm run typecheck
# From repository root:
python3 -m pytest -q tests
```

`npm test` uses synthetic Google profiles and Auth.js encrypted-session fixtures;
the real-Postgres tests are explicitly skipped unless `TEST_DATABASE_URL` points to
a disposable local database. Those tests create/drop only their own temporary
schemas. To include it, start a fresh local Postgres and set `TEST_DATABASE_URL`
(not `DATABASE_URL`) for `npm test`. The production proxy regression reads `AUTH_URL` from `render.yaml`, starts the
built server on `0.0.0.0`, sends Render-style headers, and checks the real Google
authorization `redirect_uri` plus relative error redirects. A test-only preload
returns static OIDC discovery and rejects all other outbound fetches. No test
contacts Google. No tests need a
model, MongoDB, the research catalog, a cloud database or real credentials.
Dependencies/browser installation requires registry/download access before the
offline test run (`npx playwright install chromium` if Chromium is absent).

Phone Playwright tests use a development-only fixture store, synthetic session
cookies encrypted with Auth.js' test secret, and actual Auth.js session/CSRF/signout
handlers. `DRAMMERLY_E2E=1` is rejected by production store initialization; it must
never be set on Render. This proves app policy and screen states, not a full Google
OAuth exchange. The fixture mode is invoked only by the test runner. The copied
tokens/Google button asset and the small adapted static fingerprint illustration
come from the approved design; its 104 sample tastings are illustrative, not live
catalog data. System serif/body fonts are used; the design Google Sans button
font and its OFL license are bundled locally, with no runtime font network.

## Jeremy's real Google verification

After Blueprint sync and environment setup, use a private browser window:

1. Open `/api/health` signed out: HTTP 200 with `status: ok` and the catalog state. Open `/`:
   reach the sign-in screen. Click **Continue with Google**; signing-in feedback
   should appear, then Google's consent/account selection.
2. Choose a verified, allowlisted Google account. Return to the same app origin,
   see the saved display name and **Sign out**. Reload and confirm still signed in.
3. Confirm the callback after Google consent stays on `AUTH_URL` and never
   includes `0.0.0.0` or the internal port. Click **Sign out**. Return to sign-in; reload `/` and confirm no signed-in page.
4. Choose a verified Google account which is allowed by Google's testing consent
   policy but absent from Drammerly's allowlist. It must show **invite-only** and
   must not create an authenticated session. No email should appear in the message.
5. Start sign-in and cancel at Google's consent screen. Expect the **Sign-in
   didn’t finish** state with retry; no authenticated session. If Google simply
   closes the tab/window, reopening `/` should still be signed out.
6. Sign in with the invited account, remove that email through the allowlist CLI,
   then reload `/` or request `/api/auth/session`. Access must be denied. Restart
   the service and verify the old seed does not re-add that email. Re-add explicitly
   only if desired. Test another allowed session remains unaffected.
7. Interrupt the network during the sign-in request: show connection-failure
   feedback and allow retry. Verify on the actual phone and check cookies over
   HTTPS carry Secure/HttpOnly/SameSite=Lax. Do not share cookies or secrets.

## Still missing

No catalog bundle import, whisky page (slice 2c), tastings, recommendations,
allowlist admin UI, or display-name editor. No full component migration. Real
Google consent, Render sync/deploy and real-device behavior need the checks above.
The Python catalog and its evidence remain unchanged.

Catalog import remains a local candidate until its separate push/import authorization. See docs/drammerly-catalog-import.md; no real catalog data belongs in Git.
