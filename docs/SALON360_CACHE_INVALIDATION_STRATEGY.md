# Salon360 — Cache Invalidation Strategy

## O(1) Namespace Versioning (Zero `KEYS *` Sweeps)
Every cached key belongs to a top-level namespace (e.g. `public:`, `dashboard:`, `appts:`, `reports:`, `staff:`, `catalog:`, `wallets:`, `auth:`).
`commit_and_invalidate(db, *prefixes)` commits the PostgreSQL transaction first, then:
1. Clears matching L1 in-process keys (`app_cache.invalidate_prefix(p)`).
2. Sends a single Upstash `/pipeline` `INCR salon360:v1:ns:<namespace>` per affected namespace, immediately invalidating stale entries across all Vercel function instances.

## Never-Cached Operations (Authoritative DB Only)
- Booking creation, slot holds, and live availability checks (`BookingService` / `AvailabilityService` write paths)
- Payment verification, gateway webhooks, and refunds
- Wallet balance mutations
- Authentication, login, refresh, and permission checks on write

## TTL Policy Summary
- Public branches (`public:branches`): `300s` + CDN `s-maxage=60, stale-while-revalidate=300`
- Auth profile (`auth:profile:{user_id}`): `300s`
- Settings (`settings:...`): `60s`
- Dashboard summaries (`dashboard:summary:...`): `45s`
- Reports & analytics (`reports:...`): `30s`
- Catalog & staff lists: `30s–45s`
