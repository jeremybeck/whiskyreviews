# Drammerly placeholder app

The app is in `app/`, separate from the Python catalog tools. This first scaffold
contains a mobile-first home page saying **Drammerly** and a health endpoint.

## Run locally

Use Node **24.3.0**, pinned in `app/package.json`. From the repo root:

```bash
cd app
npm ci
npm run dev
```

Open `http://localhost:3000`. No environment variables or secrets are needed.
For the production build and server:

```bash
npm run build
npm start
```

`GET /api/health` returns HTTP 200 with `{"status":"ok"}`. The production server
binds to `0.0.0.0` and uses the platform's `PORT` (3000 locally by default).
For example, `PORT=3100 npm start` serves at `http://localhost:3100`.

Dependencies are pinned to the design project's versions: Next.js 16.5.3,
React/React DOM 19.3.1, TypeScript 5.9.3 and its locked type-package versions.
The placeholder uses plain CSS and system fonts; no design components or external
fonts are loaded. `npm ci` requires access to the npm registry on a fresh install.

## Render setup

- Repository branch: **`feature/drammerly-app`**.
- Blueprint path: **`render.yaml`** at the repository root.
- Service: **`drammerly`**, Node runtime, Starter plan.
- Root directory: **`app`**. Build/start commands run from there.
- Build: **`npm ci && npm run build`**.
- Start: **`npm start`**. Health check: **`/api/health`**.

Jeremy connects the repository in Render's Blueprint setup, selects the branch
above, and supplies `render.yaml` as the Blueprint path. The flat root `services`
list describes one web service. It has `autoDeploy: true` as assigned, so commits
to the selected service branch can trigger builds after Jeremy creates it.
The expected URL is `https://drammerly.onrender.com`; confirm the actual URL
assigned by Render during setup. No service is created by checking in this file.
Deployment and spending remain Jeremy's action.

References: [Render Blueprint specification](https://render.com/docs/blueprint-spec)
and [Next.js CLI](https://nextjs.org/docs/app/api-reference/cli/next).
Render's current reference calls `autoDeploy` deprecated in favor of
`autoDeployTrigger`; this slice retains the explicitly assigned field. Live
Render validation and deployment have not been performed. The Blueprint passed
local validation against Render's published JSON Schema on 2026-12-28; the schema
snapshot and its hash are recorded in the slice proof. The Render CLI was not
installed, and no authenticated validation API was called.

## Not built yet

This is a placeholder. It has no Google sign-in, allowlist, database, catalog
bundle import, whisky pages, tasting flow, recommendations or copied design
components. Postgres and auth secrets belong to a later authorized slice.
The root Python project and its evidence data are unchanged.
