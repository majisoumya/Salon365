# Salon360 Role Portals — Controlled Production Deployment & Handover Guide

## 1. Portal Architecture & Deployment URLs

All five web applications connect to **one shared FastAPI backend** and **one shared PostgreSQL database**. No portal maintains a local database or hardcoded copy of business data.

| Surface | Directory | Local Port | Recommended Production Domain / Route |
| :--- | :--- | :---: | :--- |
| **Customer Booking Site** | `frontend/` | `3000` | `https://book.<domain>` (or `https://<domain>`) |
| **Owner Portal** | `frontend-owner/` | `3001` | `https://owner.<domain>` |
| **Branch Manager Portal** | `frontend-branch-manager/` | `3002` | `https://manager.<domain>` |
| **Receptionist Portal** | `frontend-receptionist/` | `3003` | `https://desk.<domain>` |
| **Stylist Portal** | `frontend-stylist/` | `3004` | `https://stylist.<domain>` |
| **Shared Backend API** | `backend/` | `8000` | `https://api.<domain>` (`/api/v1/*`) |

---

## 2. Production Environment Variables

### Backend (`backend/` / `.env`)
Never commit `.env` to version control. Configure these values in your secret manager / deployment environment:

- **Core & Fail-Fast Security (`validate_production_security()` in `backend/app/core/config.py`)**:
  - `APP_ENV=production` *(disables `/docs`, `/redoc`, `/api/v1/openapi.json`)*
  - `SECRET_KEY=<32+ char cryptographically random secret>` *(must NOT contain `dev-insecure`)*
  - `JWT_SECRET=<32+ char cryptographically random secret>` *(must NOT contain `dev-insecure`)*
  - `COOKIE_SECURE=true` *(enforced by startup validation when `APP_ENV=production`)*
  - `COOKIE_DOMAIN=.<domain>` *(if sharing cookies across subdomains, or omit for host-only)*
- **CORS & Allowed Origins**:
  - `ALLOWED_ORIGINS=https://<domain>,https://owner.<domain>,https://manager.<domain>,https://desk.<domain>,https://stylist.<domain>`
- **Database & Redis**:
  - `DATABASE_URL=postgresql+asyncpg://<user>:<password>@<host>:5432/<db>`
  - `DATABASE_SSL_MODE=require`
  - `REDIS_URL=rediss://...`
- **External Integrations (No Test/Fake Providers in Production)**:
  - `WHATSAPP_PROVIDER=meta` + `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`
  - `PAYMENT_PROVIDER=razorpay` + `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`
  - `LLM_PROVIDER=openai` + `LLM_API_KEY`
  - `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`
- **Observability**:
  - `LOG_LEVEL=INFO`, `LOG_FORMAT=json`, `SENTRY_DSN=<sentry-dsn>`

### Frontend Portals (`frontend`, `frontend-owner`, `frontend-branch-manager`, `frontend-receptionist`, `frontend-stylist`)
- `NEXT_PUBLIC_API_BASE_URL=/api/v1` (or `https://api.<domain>/api/v1`)
- `API_INTERNAL_URL=https://api.<domain>` (server-side Next.js rewrite destination in `next.config.mjs`)

---

## 3. Database Migrations & RBAC Registry Verification

1. **Apply SQL Migrations in Order (`database/`)**:
   - `01_extensions_and_helpers.sql` through `11_appointments_and_scheduling.sql`
   - `12_rbac_central_registry_and_overrides.sql` (creates `user_permissions` and upserts the 30 central permission keys).
2. **Verify RBAC Registry Baseline**:
   ```bash
   cd backend
   python scripts/sync_rbac_registry.py
   ```
   Expected output: `owner` = 30, `branch_manager` = 24, `receptionist` = 10, `stylist` = 3 (`missing=[], extra=[]`).
   *(Do not pass `--reconcile` unless intentionally restoring missing baseline grants.)*

---

## 4. Production Build & Startup Verification

Build all five Next.js apps (`output: "standalone"`):
```bash
npm --prefix frontend run build
npm --prefix frontend-owner run build
npm --prefix frontend-branch-manager run build
npm --prefix frontend-receptionist run build
npm --prefix frontend-stylist run build
```
Verify backend health & readiness:
- `GET https://api.<domain>/health` → `200 OK`
- `GET https://api.<domain>/ready` → `200 OK`

---

## 5. Authentication, Dynamic Permission Propagation & Branch Isolation

- **Portal Entry Points & Wrong-Portal Denial**: Each portal calls `POST /api/v1/auth/login` with its server-checked `portal` identifier (`owner`, `branch_manager`, `receptionist`, `stylist`). Users without access to that portal are denied (`403`) or shown their authorized portal(s).
- **Dynamic Permission Propagation**:
  - Role/override/status changes call `commit_and_invalidate(db, "rbac:", "auth:profile:{user_id}", "auth:")` and bump `permission_version`.
  - Responses carry `X-Permission-Version`; `PortalAuthProvider` also checks `GET /api/v1/auth/permission-version` every 15s and on window `focus`/`visibilitychange`, refreshing `/auth/me` or signing out deactivated users immediately.
- **Branch Isolation**: Enforced server-side via `require_permission(...)`, `enforce_branch_access(...)`, `UserSummary.can_access_branch(...)`, and Stylist own-record filtering (`Staff.user_id == user.id`).

---

## 6. Backup, Monitoring & Rollback Plan

### Backup & Recovery
1. Enable automated daily PostgreSQL snapshots / WAL archiving (`pg_dump` before any migration or release).
2. Store encrypted backups off-instance with 30-day retention; test restore into a staging database prior to cutover.

### Logs, Error Monitoring & Audit Logs
- Structured JSON logs (`LOG_FORMAT=json`) with `X-Request-ID` correlation (`RequestIdMiddleware`).
- Exception tracking via `SENTRY_DSN`.
- Append-only security & administrative `AuditLog` (`GET /api/v1/audit/logs`) recording `role.permissions_updated`, `user.created`, `user.status_updated`, `user.override_updated`, `user.override_removed`, and `user.password_reset_by_admin`.

### Rollback Plan
1. Keep the previous Docker image / build artifact tagged (`v_prev`) for `backend` and all 5 Next.js frontends.
2. Because `12_rbac_central_registry_and_overrides.sql` is additive (`user_permissions` table + upsert), rolling back application containers does not break existing tables.
3. If a database restore is ever required, restore from the pre-deployment PostgreSQL snapshot, redeploy `v_prev` containers, and flush Redis cache (`FLUSHDB`).
