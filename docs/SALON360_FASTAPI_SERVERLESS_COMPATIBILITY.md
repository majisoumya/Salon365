# Salon360 — FastAPI Serverless Compatibility Audit (Vercel)

## 1. Lifespan & Cold-Start Behavior
- `backend/app/main.py` runs `lifespan` (`setup_logging`, `settings.validate_production_security()`, and `await check_db_connection()`).
- In `production`, `validate_production_security()` enforces 32+ char `SECRET_KEY` and `JWT_SECRET` and `COOKIE_SECURE=true`.
- `backend/api/index.py` adds `backend/` to `sys.path` and exports `app` from `app.main`.

## 2. Database Connection Lifecycle & Pooling
- **Finding Fixed:** `backend/app/db/session.py` previously created a fixed `pool_size=20, max_overflow=20` pool (up to 40 connections per process). Under Vercel serverless scaling, multiple concurrent Python Function instances could exhaust Supabase connection limits.
- **Fix Applied:** When `VERCEL` environment variable is present (set automatically by Vercel), `session.py` now uses SQLAlchemy `NullPool` so each request opens/closes a lightweight connection through Supabase's Transaction Pooler (port `6543`) with `statement_cache_size=0` and `prepared_statement_cache_size=0`.

## 3. Background Tasks & `asyncio.create_task`
- **Finding Fixed:** `backend/app/services/public_booking_service.py` used `asyncio.create_task(_dispatch_notifications_bg(...))` after online booking creation. On Vercel serverless, un-awaited background tasks are frozen/terminated once the HTTP response returns.
- **Fix Applied:** When `VERCEL` is set, `public_booking_service.py` now `await`s `_dispatch_notifications_bg(...)` before returning so WhatsApp/Email booking confirmations complete reliably.
- `backend/app/services/booking_service.py` uses FastAPI `BackgroundTasks`, which Starlette executes before completing the ASGI response lifecycle.

## 4. Celery Beat / Periodic Jobs
- **Incompatibility:** Vercel Python Functions are stateless request/response handlers and cannot run persistent Celery workers or Celery Beat daemons.
- **Mitigation:** `backend/app/workers/celery_app.py` already degrades gracefully when `celery` is omitted from `backend/requirements.txt`. Periodic reminders, retention rules, and scheduled campaigns can be triggered via **Vercel Cron Jobs** (or an external cron) calling the existing secured endpoints:
  - `POST /api/v1/notifications/reminders/process`
  - `POST /api/v1/marketing/retention-rules/run`
  - `POST /api/v1/marketing/campaigns/process`

## 5. In-Memory Cache (`backend/app/core/cache.py`)
- `TTLCache` lives in-process per serverless instance. Writes invalidate only the handling instance's cache; other warm instances expire naturally within 20–60s TTLs. RBAC permission changes remain protected by server-side DB checks and `X-Permission-Version`.

## 6. WebSockets, Webhooks & Future MCP
- **WebSockets:** None used in `backend/app/`. Real-time updates use polling / `BroadcastChannel` + `X-Permission-Version` headers, which are 100% Vercel-compatible.
- **WhatsApp & Razorpay Webhooks:** Both process synchronously within the request lifecycle and persist state to Supabase before returning `200 OK`. `backend/vercel.json` sets `maxDuration: 30` to accommodate LLM/WhatsApp/SMTP latency.
- **Future Embedded MCP Server:** Must use **stateless Streamable HTTP** (`stateless_http=True`), with any session/tool state stored in Supabase PostgreSQL (never in-memory dictionaries).
