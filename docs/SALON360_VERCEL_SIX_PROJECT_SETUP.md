# Salon360 — Six-Project Vercel Setup Guide

Create **six independent Vercel projects** connected to the same GitHub repository (`majisoumya/Salon365`).

## 1. Project Matrix

| Vercel Project Name | Root Directory | Framework Preset | Build Command | Output Directory | Include Files Outside Root Directory |
|---|---|---|---|---|---|
| `salon360-api` | `backend` | Other / Python (FastAPI) | *(auto via `requirements.txt` & `vercel.json`)* | *(N/A - Python Function)* | Off |
| `salon360-customer` | `frontend` | Next.js | `npm run build` | `.next` | Off |
| `salon360-owner` | `frontend-owner` | Next.js | `npm run build` | `.next` | Off |
| `salon360-manager` | `frontend-branch-manager` | Next.js | `npm run build` | `.next` | **ON (Required for `../packages/portal-shared`)** |
| `salon360-reception` | `frontend-receptionist` | Next.js | `npm run build` | `.next` | **ON (Required for `../packages/portal-shared`)** |
| `salon360-stylist` | `frontend-stylist` | Next.js | `npm run build` | `.next` | **ON (Required for `../packages/portal-shared`)** |

## 2. Critical Vercel Settings per Project

### A. `salon360-api` (`backend/`)
- Uses `backend/vercel.json` (`rewrites` -> `/api/index`, `maxDuration: 30`), `backend/api/index.py` (exports `app`), `backend/requirements.txt`, and `backend/.python-version` (`3.11`).
- Deploy `salon360-api` **first** so you have its live `https://salon360-api.vercel.app` URL for the 5 frontends' `API_INTERNAL_URL`.

### B. `salon360-manager`, `salon360-reception`, `salon360-stylist`
- **Mandatory:** In Vercel Project Settings -> **General** -> **Root Directory**, enable **"Include source files outside of the Root Directory in the Build Step"**. Without this, `file:../packages/portal-shared` will fail during `npm install` / `next build`.
- Node.js version: `20.x` (matches `@types/node: ^20.17.6`).

### C. All 5 Frontends (`salon360-customer`, `salon360-owner`, `salon360-manager`, `salon360-reception`, `salon360-stylist`)
- Set `API_INTERNAL_URL=https://<your-salon360-api-domain>` in Vercel Environment Variables **before** building, because `next.config.mjs` evaluates `apiInternalOrigin` at build/boot time for `/api/v1/:path*` `rewrites()`.
- Keep `NEXT_PUBLIC_API_BASE_URL=/api/v1` so browser requests go through Next.js same-origin rewrites and `HttpOnly` refresh cookies work across all portals.
