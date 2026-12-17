# Salon360 — Production Performance Deployment & Rollback Guide

## 1. Provision Upstash Redis (After Approval)
1. In **Vercel Dashboard → `salon365` → Storage → Create Database → Upstash Redis** (or Upstash Console).
2. Choose region **US East (`iad1` / `us-east-1`)** to match `salon365` functions.
3. Start with **Free Tier** (`$0/mo`, 10k cmds/day) or **Pay-As-You-Go** (`$0.20 / 100k cmds`).
4. Ensure `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN` (or `KV_REST_API_URL` / `KV_REST_API_TOKEN`) are attached to `salon365` Production env vars.

## 2. Deploy & Verify
1. Push / deploy `salon365` (backend) and the 5 frontend Vercel projects (`frontend`, `frontend-owner`, `frontend-branch-manager`, `frontend-receptionist`, `frontend-stylist`).
2. Verify `GET https://salon365.vercel.app/health/cache` reports `"redis_enabled": true`.
3. Verify `GET https://salon365.vercel.app/api/v1/public/branches` returns `X-Cache: MISS` on first hit and `X-Cache: HIT` on subsequent hits.

## 3. Rollback
- Set `CACHE_ENABLED=false` on Vercel `salon365` (or remove `UPSTASH_REDIS_REST_*`) to revert to PostgreSQL immediately without redeploying code.
