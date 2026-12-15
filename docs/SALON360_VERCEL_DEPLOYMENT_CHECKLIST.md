# Salon360 — Vercel Deployment Checklist & Verification Report

## 1. Pre-Deployment Verification Results (Observed)

| Check | Scope | Result |
|---|---|---|
| Vercel Entrypoint (`VERCEL=1`) | `backend/api/index.py` (`app.main:app`, `NullPool` check) | **PASSED** (`VERCEL_ENTRYPOINT_OK Salon360 Platform`) |
| Backend Regression Tests | `test_auth.py`, `test_customer_portal.py`, `test_receptionist_wallet_read_only.py`, `test_stylist_portal_complete.py`, `test_owner_staff_directory.py`, `test_notifications_and_reminders.py`, `test_availability.py` | **52 passed** |
| Customer Frontend Build (`frontend`) | `npm run build` (`next build`) | **PASSED** (7/7 pages) |
| Owner Portal Build (`frontend-owner`) | `npm run build` (`next build`) | **PASSED** (22/22 pages) |
| Branch Manager Build (`frontend-branch-manager`) | `npm run build` (`tsc --noEmit -p tsconfig.typecheck.json && next build`) | **PASSED** (19/19 pages) |
| Receptionist Build (`frontend-receptionist`) | `npm run build` (`tsc --noEmit -p tsconfig.typecheck.json && next build`) | **PASSED** (11/11 pages) |
| Stylist Build (`frontend-stylist`) | `npm run build` (`tsc --noEmit -p tsconfig.typecheck.json && next build`) | **PASSED** (13/13 pages) |

> **Note on Live Supabase Connectivity:** Inside this offline sandbox, live DNS resolution to Supabase (`db.*.supabase.co`) is blocked (`[Errno 11001] getaddrinfo failed`). Live DB connectivity, end-to-end Vercel URL routing, and live webhook delivery must be smoke-tested immediately after deploying `salon360-api` on Vercel.

## 2. Deployment Order (Wait for Owner Approval Before Executing)
1. **Push latest preparation commit to GitHub (`main`)**.
2. **Deploy `salon360-api` first** (Root Directory: `backend`) with production secrets (`DATABASE_URL` pointing to Supabase Transaction Pooler port `6543`, `APP_ENV=production`, `COOKIE_SECURE=true`, 32+ char `SECRET_KEY` & `JWT_SECRET`, `ALLOWED_ORIGINS`).
3. **Verify `salon360-api` health:** `GET https://<api-domain>/api/v1/health/ready` returns `200 OK` and database check passes.
4. **Deploy the 5 frontends** (`salon360-customer`, `salon360-owner`, `salon360-manager`, `salon360-reception`, `salon360-stylist`) with:
   - `API_INTERNAL_URL=https://<api-domain>`
   - `NEXT_PUBLIC_API_BASE_URL=/api/v1`
   - **"Include source files outside of the Root Directory in the Build Step"** enabled for `salon360-manager`, `salon360-reception`, and `salon360-stylist`.
5. **Update `ALLOWED_ORIGINS`** on `salon360-api` with the exact final `https://*.vercel.app` (or custom) domains of all 5 frontends.
6. **Configure Vercel Cron / External Scheduler** (if periodic reminders/campaigns are needed without Celery Beat) to call:
   - `POST /api/v1/notifications/reminders/process`
   - `POST /api/v1/marketing/retention-rules/run`
   - `POST /api/v1/marketing/campaigns/process`
7. **Post-Deploy Smoke Tests:**
   - Customer login + branch catalog + booking + Razorpay checkout.
   - Owner, Branch Manager, Receptionist, and Stylist login + wrong-portal denial + refresh session persistence.
   - WhatsApp & Razorpay webhook verification.
