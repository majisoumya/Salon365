# Salon360 — Complete Platform Performance Baseline

Recorded: `2026-12-17` (before Redis & full-stack optimizations).

## 1. Architecture & Application Inventory
| Application | Directory | Framework | Key Routes |
| --- | --- | --- | --- |
| FastAPI Backend | `backend/` | FastAPI `>=0.111.0`, SQLAlchemy Async, `asyncpg` | `/health`, `/api/v1/*`, `/mcp/` |
| Customer Website | `frontend/` | Next.js `14.2.35`, React `18.3.1` | `/`, `/book`, `/b/[branchSlug]/book`, `/account`, `/payments/checkout` |
| Owner Portal | `frontend-owner/` | Next.js `14.2.35`, React `18.3.1` | `/dashboard`, `/reports`, `/appointments`, `/assistant`, `/customers`, `/staff` |
| Branch Manager Portal | `frontend-branch-manager/` | Next.js `14.2.35`, React `18.3.1`, `@salon360/portal-shared` | `/dashboard`, `/appointments`, `/staff`, `/reports`, `/inventory`, `/payments` |
| Receptionist Portal | `frontend-receptionist/` | Next.js `14.2.35`, React `18.3.1`, `@salon360/portal-shared` | `/desk`, `/appointments`, `/customers`, `/payments`, `/wallets`, `/inbox` |
| Stylist Portal | `frontend-stylist/` | Next.js `14.2.35`, React `18.3.1`, `@salon360/portal-shared` | `/dashboard`, `/appointments`, `/appointments/[id]`, `/schedule`, `/commissions` |

---

## 2. Frontend Build & Bundle Size Baseline (`next build`)
All five Next.js 14.2.35 apps share a base JS chunk footprint of **`87.3 kB`** (`chunks/117` `31.7 kB` + `chunks/fd9d1056` `53.6 kB` + `1.95 kB`).

| Portal | Key Route | Route JS | First Load JS | Client Cache Status |
| --- | --- | --- | --- | --- |
| Customer Website (`frontend`) | `/` | `13.8 kB` | `111 kB` | None (raw `fetch` per mount) |
| Customer Website (`frontend`) | `/book` | `177 B` | `123 kB` | None (raw `fetch` per mount) |
| Owner Portal (`frontend-owner`) | `/dashboard` | `6.61 kB` | `115 kB` | In-memory `admin-cache.ts` (60s TTL) |
| Owner Portal (`frontend-owner`) | `/reports` | `16.7 kB` | `126 kB` | In-memory `admin-cache.ts` |
| Owner Portal (`frontend-owner`) | `/assistant` | `11.8 kB` | `111 kB` | SSE streaming + session DB persistence |
| Branch Manager (`frontend-branch-manager`) | `/dashboard` | `4.51 kB` | `112 kB` | **None** (refetches on every route change) |
| Branch Manager (`frontend-branch-manager`) | `/appointments` | `3.41 kB` | `111 kB` | **None** |
| Receptionist (`frontend-receptionist`) | `/appointments` | `12 kB` | `120 kB` | **None** |
| Receptionist (`frontend-receptionist`) | `/desk` | `3.63 kB` | `112 kB` | **None** |
| Stylist (`frontend-stylist`) | `/dashboard` | `6.36 kB` | `114 kB` | **None** |
| Stylist (`frontend-stylist`) | `/appointments/[id]` | `6.6 kB` | `114 kB` | **None** |

---

## 3. Live Vercel Backend Latency Baseline (`https://salon365.vercel.app`)
Measured with 5 sequential HTTPS requests per endpoint:

| Endpoint | HTTP | Payload Size | Min | Median (P50) | Max (Cold/Miss) |
| --- | --- | --- | --- | --- | --- |
| `GET /health` | 200 | `101 B` | `277.0 ms` | `290.0 ms` | `506.4 ms` |
| `GET /api/v1/public/branches` | 200 | `911 B` | `256.5 ms` | `294.2 ms` | **`3316.9 ms`** |

---

## 4. Supabase PostgreSQL Baseline
- **Existing Indexes:** `378` indexes in `public` schema (`pg_indexes` query: `4780.0 ms`).
- **Observed Remote Single-Query Latency (WAN + SSL):**
  - `SELECT count(*) FROM appointments` (24 rows): `509.4 ms`
  - `SELECT count(*) FROM customers` (11 rows): `483.8 ms`
  - `SELECT count(*) FROM payments` (16 rows): `506.7 ms`
  - `SELECT count(*) FROM branches` (2 rows): `499.2 ms`
  - `SELECT count(*) FROM services` (5 rows): `494.9 ms`
  - `SELECT count(*) FROM staff` (5 rows): `496.2 ms`
- **Pooling on Vercel:** `NullPool` with `statement_cache_size=0` and `prepared_statement_cache_size=0` for Supavisor port `6543` compatibility.

---

## 5. Primary Bottlenecks Identified
1. **In-Memory-Only Backend Cache (`backend/app/core/cache.py`):** `TTLCache` lives inside a single Vercel serverless instance. Cold starts or horizontal instances miss cache (`3.3s` spike on `/api/v1/public/branches`), and invalidations on one instance do not clear another instance.
2. **High Per-Query Supabase WAN Latency (~500 ms/query):** Uncached endpoints or cold instances executing multiple sequential DB queries accumulate `1.5s–3s+` latency.
3. **Missing Client-Side Request Cache & Deduplication in 4 of 5 Frontends:** Only `frontend-owner` had `admin-cache.ts`; `frontend`, `frontend-branch-manager`, `frontend-receptionist`, and `frontend-stylist` re-fetch reference and dashboard endpoints on every navigation.
4. **Disabled Image Optimization (`images: { unoptimized: true }`):** Present across all 5 `next.config.mjs` files.
5. **No Cache Hit/Miss Observability:** No `X-Cache` header or `/health/cache` metrics endpoint to verify hit rates.
