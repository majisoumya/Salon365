# Salon360 — Load & Regression Test Report

## Automated Regression Suite (Post-Optimization)
- `backend/tests/test_health.py` (`test_liveness_endpoint`, `test_readiness_endpoint`, `test_api_v1_health_prefix`) → **3 passed**
- `backend/tests/test_branches.py` (10 tests including `test_public_branches_accessible_without_auth` against live Supabase) → **10 passed**
- `backend/tests/test_dashboard.py` (`test_dashboard_summary_requires_auth`) → **1 passed**
- `backend/tests/test_owner_assistant.py` (11 tests including Groq provider, analytics tools, and session isolation) → **11 passed**

## Live Baseline vs Post-Redis Expectations
- **Baseline (without Upstash Redis):** `GET /api/v1/public/branches` P50 `294.2 ms`, Cold/Miss `3316.9 ms`; remote Supabase single query `483–509 ms`.
- **Note on Live After-Benchmark:** Upstash Redis has not yet been provisioned on Vercel (awaiting your approval per strict infrastructure rules), so `X-Cache` currently runs in `l1_memory_fallback` mode until `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN` are added.
