# Salon360 — Upstash Redis Architecture

## Why HTTP/REST Instead of Persistent TCP Redis
On Vercel Python Serverless Functions, persistent TCP connections (`redis://`) risk socket exhaustion and cold-start TLS handshake overhead. `UpstashRestCache` (`backend/app/core/cache.py`) uses `httpx.AsyncClient` against Upstash's `/pipeline` REST endpoint with a `1.5s` timeout.

## Environment Variables
Supported automatically on Vercel (`salon365` backend):
- `UPSTASH_REDIS_REST_URL` (or Vercel Marketplace alias `KV_REST_API_URL`)
- `UPSTASH_REDIS_REST_TOKEN` (or Vercel Marketplace alias `KV_REST_API_TOKEN`)
- `CACHE_ENABLED=true`
- `CACHE_KEY_PREFIX=salon360:v1`

## Recommended Tier & Cost
- **Development / Initial Production:** Upstash Redis **Free Tier** (`$0/mo`, 256 MB, 10,000 commands/day).
- **Scale Tier:** Upstash **Pay-As-You-Go** (`$0.20 / 100,000` commands, no fixed monthly minimum).
- **Recommended Region:** `us-east-1` (`iad1`) matching the `salon365` Vercel function region.

## Key Naming & Tenant Isolation
- Keys follow `salon360:v1:<namespace>v<version>:<logical_key>`.
- Admin/dashboard/report keys include `organization_id` and `user_scope_key(user)` (`owner` | `org` | sorted `branch_id`s) so one tenant or branch manager can never read another's cached payload.

## Graceful Degradation
If `UPSTASH_REDIS_REST_URL` / `TOKEN` are empty or Upstash returns an error/timeout, `cached_fetch` logs a warning, increments `errors`, and falls back to L1 `TTLCache` and Supabase PostgreSQL without failing requests.
