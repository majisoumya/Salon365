# Salon360 — Vercel Deployment Audit

## 1. Repository & Six-Application Architecture

| # | Application | Root Directory | Framework / Runtime | Package / Dependency Manifest | Entrypoint |
|---|---|---|---|---|---|
| 1 | Backend API | `backend` | FastAPI (`>=0.111.0`), Python `3.11` | `backend/requirements.txt`, `backend/pyproject.toml` | `backend/api/index.py` -> `app.main:app` |
| 2 | Customer Website | `frontend` | Next.js `14.2.35` (`^14.2.25`), React `18.3.1` | `frontend/package.json` (`npm`) | `frontend/app/page.tsx` (App Router SSR + client) |
| 3 | Owner Portal | `frontend-owner` | Next.js `14.2.35` (`^14.2.25`), React `18.3.1` | `frontend-owner/package.json` (`npm`) | `frontend-owner/app/page.tsx` (App Router) |
| 4 | Branch Manager Portal | `frontend-branch-manager` | Next.js `14.2.35` (`^14.2.25`), React `18.3.1` | `frontend-branch-manager/package.json` (`npm`) | `frontend-branch-manager/app/page.tsx` (App Router) |
| 5 | Receptionist Portal | `frontend-receptionist` | Next.js `14.2.35` (`^14.2.25`), React `18.3.1` | `frontend-receptionist/package.json` (`npm`) | `frontend-receptionist/app/page.tsx` (App Router) |
| 6 | Stylist Portal | `frontend-stylist` | Next.js `14.2.35` (`^14.2.25`), React `18.3.1` | `frontend-stylist/package.json` (`npm`) | `frontend-stylist/app/page.tsx` (App Router) |

## 2. Backend Technical Audit (`backend/`)
- **Python Version:** `3.11` (`backend/.python-version`, `requires-python = ">=3.11"`).
- **Database Driver & ORM:** `sqlalchemy[asyncio]>=2.0.30` with `asyncpg>=0.29.0,<0.31.0` (`asyncpg==0.30.0` verified locally).
- **Migrations & SQL Scripts:** `database/01_extensions_and_helpers.sql` through `database/12_rbac_central_registry_and_overrides.sql` plus `alembic` configured in `backend/`.
- **Authentication & Sessions:** JWT access tokens (15 min TTL) + `HttpOnly` refresh cookies (`COOKIE_DOMAIN`, `COOKIE_SECURE`).
- **CORS:** `CORSMiddleware` configured via `ALLOWED_ORIGINS` (`Settings.allowed_origins_list`).
- **Webhooks:**
  - WhatsApp Cloud API: `GET/POST /api/v1/whatsapp/webhook`
  - Razorpay Payments: `POST /api/v1/payments/webhook/razorpay`
- **File Uploads:** No multipart local-disk upload persistence required for core booking/portal operations (customer avatars are validated URLs/data).
- **MCP Server:** Not currently mounted inside `backend/app/`; future embedded MCP must use stateless Streamable HTTP (`stateless_http=True`) with state persisted in Supabase.
- **Background Workers:** `backend/app/workers/celery_app.py` (Celery + Redis) is optional and gracefully degrades (`celery_app = None` when `celery` is not installed). Periodic triggers are also exposed via HTTP endpoints (`/api/v1/notifications/reminders/process`, `/api/v1/marketing/retention-rules/run`, `/api/v1/marketing/campaigns/process`).

## 3. Frontend Technical Audit
- **SSR vs Static Export:** All 5 frontends use Next.js App Router with dynamic routes (e.g. `/appointments/[id]`, `/book`, `/account`) and server-side `rewrites()` in `next.config.mjs` proxying `/api/v1/:path*` to `API_INTERNAL_URL`. **Do not** convert to `output: "export"`; deploy with Vercel's default Next.js SSR/hybrid runtime.
- **Shared Workspace Package:** `frontend-branch-manager`, `frontend-receptionist`, and `frontend-stylist` depend on `@salon360/portal-shared` (`file:../packages/portal-shared`) via `transpilePackages: ["@salon360/portal-shared"]`.
- **Same-Origin Cookie Advantage:** Because all 5 frontends default `NEXT_PUBLIC_API_BASE_URL=/api/v1` and proxy via `next.config.mjs` `rewrites()` to `API_INTERNAL_URL`, browser requests stay same-origin on each portal's Vercel domain, avoiding third-party cookie blocking on `HttpOnly` refresh tokens.
