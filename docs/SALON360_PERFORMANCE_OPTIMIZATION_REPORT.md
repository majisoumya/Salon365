# Salon360 — Complete Platform Performance Optimization Report

## 1. Summary of Changes Implemented (Reversible, Safe)
1. **Serverless Upstash Redis HTTP/REST + L1 Cache (`backend/app/core/cache.py`, `backend/app/core/config.py`):**
   - Upgraded `cached_fetch(...)` and `commit_and_invalidate(...)` from single-instance in-memory `TTLCache` to a two-tier **L1 (in-process `TTLCache`) + L2 (Upstash Redis HTTP/REST via `httpx.AsyncClient`)** cache.
   - Added O(1) versioned namespace invalidation (`salon360:v1:ns:<namespace>` `INCR`), Pydantic `BaseModel` serialization/deserialization, 1.5s Redis timeout, automatic DB fallback when Redis is unconfigured/unreachable, and hit/miss/error metrics.
2. **Observability (`backend/app/main.py`, `backend/app/api/v1/health.py`):**
   - Added `X-Cache: HIT | MISS | BYPASS` header alongside `X-Response-Time` and `X-Request-ID`.
   - Added slow-request warning logs (`> 1.5s`) without secrets or PII.
   - Added `GET /health/cache` returning non-sensitive cache hit/miss/error telemetry, and updated `/ready` to report `upstash_rest` vs `l1_memory_fallback`.
3. **Public Edge Caching (`backend/app/api/v1/branches.py`):**
   - Added `Cache-Control: public, s-maxage=60, stale-while-revalidate=300` on `GET /api/v1/public/branches` and raised its cache TTL to `300s`.
4. **All Five Frontends (`packages/portal-shared/src/api/client.ts`, `frontend-owner/lib/admin-cache.ts`):**
   - Excluded real-time sensitive routes (`/availability`, `/slots`, `/wallets`, `/payments/verify`) from browser GET caches across Owner, Branch Manager, Receptionist, and Stylist portals while keeping `25s–60s` GET caching and in-flight deduplication active for reference/dashboard reads.

## 2. Pending User Approval Before Provisioning / Deploying
- **Upstash Redis Provisioning on Vercel:** Recommended **Upstash Redis Free Tier** ($0/month, up to 10,000 commands/day, 256 MB) or **Pay-As-You-Go** ($0.20 per 100K commands) in `iad1` (US East) / closest to `salon365` Vercel functions.
- **Production Deployment:** Changes are ready locally and have **not** been deployed to production pending your approval.
