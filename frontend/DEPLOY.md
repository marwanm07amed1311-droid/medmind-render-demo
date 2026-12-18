# Deploying MedMind (React + Vite) to Vercel

## What this build actually is

Two modes, chosen at build time by `VITE_USE_MOCK`:

| Mode | Value | What runs |
|---|---|---|
| Demo (default) | `VITE_USE_MOCK=true` | Every screen reads the bundled demo data. No backend needed. The app is fully usable and openable from any device. |
| Live API | `VITE_USE_MOCK=false` | Only the facility catalogue (`/patient/find-care`) reads the backend. Every other screen still reads the bundled demo state, and report upload stops with "endpoint not available". |

So: deploy now on demo mode and it works everywhere. Live mode is a per-screen migration, not a
switch. See `ENDPOINTS.md` for the screen-by-screen list.

> For running the frontend against the team's FastAPI backend (env values, CORS, the account
> bootstrap, and what is wired), see `RUN.md`.

## Deploy

1. Push this folder to GitHub (`.gitignore` keeps `node_modules/` and `dist/` out).
2. Vercel → Add New Project → import the repo. It reads `vercel.json`, so the framework, build
   command and output directory are already set (`vite`, `npm run build`, `dist`).
3. Environment variables (Project → Settings → Environment Variables), all optional for a demo
   deploy:

   | Name | Demo deploy | Live deploy |
   |---|---|---|
   | `VITE_USE_MOCK` | `true` (or omit) | `false` |
   | `VITE_API_BASE_URL` | omit | the public FastAPI URL, no trailing slash |
   | `VITE_TENANT_ID` | `TNT-0142` or omit | the tenant id |
   | `VITE_TENANT_HEADER` | `X-Tenant-ID` or omit | `X-Tenant-ID` |

4. Deploy. Any commit re-deploys.

`vercel.json` rewrites every unknown path to `/index.html`. Without it, opening
`https://<project>.vercel.app/doctor/schedule` directly would 404, because the app uses
`BrowserRouter`. This is the one config that makes a React SPA work on a static host.

## Environment variables are public

Every `VITE_*` value is compiled into the JavaScript bundle that any visitor can read. Never put a
database URL, JWT signing secret, API key or service-role token in a `VITE_*` variable. The only
secret in this app is the tenant id, and that is a routing header, not a credential.

## Checking a live-mode build against a local backend

```bash
VITE_USE_MOCK=false VITE_API_BASE_URL=http://localhost:8000 npm run dev
```

The FastAPI backend must allow the browser origin (`http://localhost:5173` in dev, the Vercel
domain in production) and allow the `Authorization` and `X-Tenant-ID` headers, or every request
fails as a CORS error in the console.

## Local checks

```bash
npm install
npm test        # 40 checks, no network
npm run build   # production bundle into dist/
npm run preview # serve the built bundle
```

## Notes

- `npm run build` needs `node_modules/.bin` to be executable. If the project arrives as a zip that
  lost file permissions, the build stops with `sh: 1: vite: Permission denied`; running
  `npm install` again (or `chmod -R +x node_modules/.bin`) fixes it. A fresh `npm install` on Vercel
  never has this problem.
- The app stores demo state in `localStorage` under `medmind-demo-v5` and re-seeds itself each day.
  A visitor's edits stay in their own browser. Nothing is shared between devices in demo mode.
- Language toggle (Arabic / English) is client-side and switches `dir="rtl"` / `dir="ltr"`.
