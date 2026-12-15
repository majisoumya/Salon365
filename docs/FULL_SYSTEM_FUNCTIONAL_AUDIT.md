# Salon360 — Full System Functional, Security & Synchronization Audit

**Audit Date:** 2026-12-10  
**Scope:** Strictly **AUDIT-ONLY** inspection & verification across `backend/`, `frontend/`, `frontend-admin/`, and `database/`. Zero application code was modified.  
**Verification Method:** Static code & route cross-referencing, RBAC/branch-isolation inspection, schema/migration audit, `tsc --noEmit` on both Next.js apps, and `python -m pytest` backend test suite execution.

---

## 1. Executive Summary

Salon360 is a multi-tenant, multi-branch AI-powered Salon Management System built with **FastAPI + SQLAlchemy 2.0 Async + PostgreSQL** (`backend/`), an **Admin & Staff Dashboard** in **Next.js App Router + TypeScript + Tailwind CSS** (`frontend-admin/`), and a **Customer Landing, Booking, Account & Checkout Portal** (`frontend/`).

### Key Verification Metrics
| Check | Result | Notes |
|---|---|---|
| Backend Automated Suite (`python -m pytest -q --tb=short`) | **206 passed, 4 failed** (210 total, 23.18s) | 4 failures in auth OTP env suppression & mock/async test helpers |
| Admin Frontend Typecheck (`npm --prefix frontend-admin run typecheck`) | **PASS** (0 errors) | All 19 admin pages type-check cleanly |
| Customer Frontend Typecheck (`npm --prefix frontend run typecheck`) | **PASS** (0 errors) | All 5 customer pages type-check cleanly |
| Frontend-to-Backend API Route Cross-Check | **PASS** | All `fetch` paths match registered `/api/v1/*` routes |
| External Provider Live Tests (WhatsApp, Razorpay, LLM, SMTP) | **BLOCKED** | Fake/sandbox adapters configured or real dispatch prohibited in audit |

### Top Critical & High Findings
1. **HIGH (`BUG-001`):** Mobile bottom navigation in `frontend-admin/components/layout/dashboard-shell.tsx` (lines 485–513) links to `/dashboard/appointments`, `/dashboard/customers`, and `/dashboard/branches` — **404 Not Found** (actual routes are `/appointments`, `/customers`, `/branches`).
2. **HIGH (`BUG-002`):** Alembic migrations (`backend/migrations/versions/`) only contain **1** migration (`0001_foundational_tenancy_and_identity.py`), whereas `backend/app/models/` defines **18 domain model modules** and `database/` contains **11 raw SQL scripts**. Running `alembic upgrade head` on a fresh database will not create the full schema.
3. **HIGH (`BUG-003`):** `backend/app/core/config.py` ships insecure default `SECRET_KEY` and `JWT_SECRET` values with `COOKIE_SECURE: bool = False` and no startup assertion rejecting dev defaults when `APP_ENV == "production"`.
4. **MEDIUM (`BUG-004`):** `GET /api/v1/ai/logs` (`backend/app/api/v1/ai.py:120`) uses `Depends(get_current_user)` without `require_permission` or `require_owner_assistant_user`, allowing any authenticated staff user to read organization-wide AI action logs.
5. **MEDIUM (`BUG-005`):** Customer landing page (`frontend/app/page.tsx`) passes an empty `offers = []` array to `SpecialOffersSection` and uses static `APPROVED_TESTIMONIALS`, so Admin marketing campaigns/pricing offers do **not** dynamically appear on the customer landing page.

---

## 2. Project Architecture Overview

- **Backend (`backend/app/`):**
  - Entrypoint: `backend/app/main.py` (`create_app()`), mounting `RequestIdMiddleware`, `GZipMiddleware`, `CORSMiddleware`, and `api_v1_router` (`backend/app/api/v1/router.py`, 228 registered routes across 28 router modules).
  - Persistence: Async SQLAlchemy 2.0 (`postgresql+asyncpg`), PostgreSQL GiST exclusion constraints for double-booking prevention, in-memory/Redis-backed `app_cache` (`cached_fetch` + `commit_and_invalidate`).
  - Auth: Staff JWT + HttpOnly refresh token rotation (`auth.py`), Customer session JWT (`customer_portal.py`), Argon2id password hashing, 6-digit OTP password reset.
- **Admin Portal (`frontend-admin/`):**
  - 19 `page.tsx` routes: `/(auth)/login`, `/`, and 17 `(dashboard)` pages (`dashboard`, `appointments`, `branches`, `services`, `staff`, `customers`, `payments`, `wallets`, `inbox`, `marketing`, `inventory`, `commissions`, `loyalty`, `reports`, `assistant`, `roles`, `design-system`).
  - Wrapped in `DashboardShell` (`components/layout/dashboard-shell.tsx`) with sidebar navigation, `PermissionGate`, dark/light theme toggle, and mobile drawer/bottom bar.
- **Customer Portal (`frontend/`):**
  - 5 `page.tsx` routes: `/` (Landing), `/book` (Multi-step booking wizard), `/b/[branchSlug]/book` (Branch-scoped booking), `/account` (Customer profile, bookings, wallet, loyalty), `/payments/checkout` (Hosted/sandbox checkout return).

---

## 3. Modules Inspected

All 15 modules (A–O) defined in the audit specification were inspected across `frontend-admin`, `frontend`, and `backend`:

| Code | Module | Admin Route(s) | Backend Router(s) |
|---|---|---|---|
| A | Authentication & User Management | `/login`, `/roles` | `auth.py`, `users.py`, `roles.py`, `audit.py` |
| B | Dashboard | `/dashboard` | `dashboard.py` |
| C | Branch Management | `/branches` | `branches.py`, `organizations.py` |
| D | Services Management | `/services` | `catalog.py`, `pricing.py` |
| E | Staff Management | `/staff` | `staff.py` |
| F | Customer Management | `/customers` | `customers.py`, `customer_portal.py` |
| G | Appointment Management | `/appointments` | `appointments.py`, `availability.py`, `public_booking.py` |
| H | Pricing & Payments | `/payments`, `/services` | `payments.py`, `pricing.py` |
| I | Cancellation & Wallet | `/wallets`, `/appointments` | `cancellations.py`, `wallets.py` |
| J | WhatsApp & AI Receptionist | `/inbox` | `whatsapp.py`, `ai.py` |
| K | Marketing & Retention | `/marketing`, `/loyalty` | `marketing.py`, `loyalty.py`, `notifications.py` |
| L | Inventory Management | `/inventory` | `inventory.py` |
| M | Staff Commission | `/commissions` | `commissions.py` |
| N | Analytics & Reports | `/reports` | `reports.py` |
| O | AI Owner Assistant | `/assistant` | `ai.py` |

---

## 4. Module-by-Module Testing Results

| Module | Status | Summary of Findings |
|---|---|---|
| A. Auth & User Management | **PARTIALLY WORKING** | Staff login/refresh/logout & RBAC work; `test_staff_forgot_and_reset_password_flow` fails in pytest when `SMTP_HOST` is set (`dev_otp` is `None`); `test_customer_forgot_and_reset_password_lifecycle` & `test_customer_claim_existing_guest_profile_and_login` fail in pytest. |
| B. Dashboard | **PARTIALLY WORKING** | Summary KPIs & module roadmap load cleanly; `GET /api/v1/dashboard/summary` uses `get_current_user` without a granular `require_permission` guard. |
| C. Branch Management | **PASS** | CRUD, operating hours, closures, settings, and `public:branches` cache invalidation verified. Mobile bottom-nav shortcut to `/dashboard/branches` is broken (`BUG-001`). |
| D. Services Management | **PASS** | Categories, services, branch overrides, pricing rules, and `public:catalog` invalidation verified. |
| E. Staff Management | **PASS** | Staff profiles, branch assignment, shifts, leaves, service skill matrix, and `public:staff` + `availability:` cache invalidation verified. |
| F. Customer Management | **PARTIALLY WORKING** | Directory, search, notes, sensitivities, and booking history work in admin; mobile bottom-nav link to `/dashboard/customers` is broken (`BUG-001`), and 2 customer-portal auth tests fail in pytest (`BUG-006`, `BUG-007`). |
| G. Appointment Management | **PASS** | Day staff-timeline, 7-day calendar, list view, detail drawer, status transitions, reschedule, and PostgreSQL GiST double-booking protection verified. Mobile bottom-nav link to `/dashboard/appointments` is broken (`BUG-001`). |
| H. Pricing & Payments | **BLOCKED (Live Gateway)** | Quote engine, advance deposit links, offline payment recording, refunds, and `test_mode` checkout pass. Live Razorpay gateway & webhook signature tests are **BLOCKED** (`PAYMENT_PROVIDER=fake`, placeholder key). |
| I. Cancellation & Wallet | **PASS** | Cancellation policies, refund/forfeiture/carry-forward, FIFO credit lots, wallet expiry/extension, and customer `/account` wallet tab verified. |
| J. WhatsApp & AI Receptionist | **BLOCKED (Live Meta API)** | Inbox UI, two-step pending confirmation, and `fake` adapter pass. Live Meta Cloud API webhook & outbound WhatsApp delivery are **BLOCKED** (`WHATSAPP_PROVIDER=fake`). `GET /api/v1/ai/logs` lacks role/permission check (`BUG-004`). |
| K. Marketing & Retention | **PARTIALLY WORKING** | Campaigns, segments, loyalty tiers, referrals, and consent rules work in admin. `marketing/page.tsx:482` uses `window.prompt()`; `test_booking_confirmation_only_when_confirmed_and_deduplicated` fails in pytest (`BUG-008`); Offers do not sync to landing page (`BUG-005`). |
| L. Inventory Management | **PASS** | Product catalog, branch stock levels, low-stock alerts, and stock adjustment transactions wired with `inventory.read`/`inventory.write`. |
| M. Staff Commission | **PARTIALLY WORKING** | Commission rules, payout batches, and ledger work; `commissions/page.tsx:284` uses `window.prompt()` for payout reference input (`BUG-009`). |
| N. Analytics & Reports | **PASS** | Overview KPIs, revenue trend, category breakdown, staff utilization, cancellation analytics, date range filters, and CSV export endpoints wired and type-checked. |
| O. AI Owner Assistant | **BLOCKED (Live LLM)** | Session management, two-step confirmation, briefing schedules, and `OwnerAssistantService.assert_owner_or_manager` pass. Live LLM inference is **BLOCKED** (`LLM_PROVIDER=fake`). |

---

## 5. Interactive Element Testing Results

Static & handler audit across all **19** `frontend-admin` `page.tsx` files:
- **Empty `onClick={() => {}}` handlers:** **0** found across all 19 pages.
- **Browser native `window.prompt()` calls:** **2** found:
  - `frontend-admin/app/(dashboard)/commissions/page.tsx:284` (payout reference entry)
  - `frontend-admin/app/(dashboard)/marketing/page.tsx:482` (campaign rejection reason entry)
- **Broken Navigation Links:** **3** found in `frontend-admin/components/layout/dashboard-shell.tsx:485-513` (mobile bottom nav pointing to `/dashboard/appointments`, `/dashboard/customers`, `/dashboard/branches` instead of `/appointments`, `/customers`, `/branches`).
- **Unprotected Dev Page:** `frontend-admin/app/(dashboard)/design-system/page.tsx` (386 lines) renders hardcoded `SAMPLE_USERS` inside `(dashboard)` without a `PermissionGate` (`BUG-010`).

---

## 6. Backend & API Audit

- **Total Registered Routes:** 228 FastAPI routes under `/api/v1` (`backend/app/api/v1/router.py`).
- **Pytest Execution:** `Push-Location backend; python -m pytest -q --tb=short; Pop-Location`
  - **206 passed, 4 failed, 9 warnings in 23.18s**
  - Failing tests:
    1. `tests/test_auth.py::test_staff_forgot_and_reset_password_flow`
    2. `tests/test_customer_portal.py::test_customer_claim_existing_guest_profile_and_login`
    3. `tests/test_customer_portal.py::test_customer_forgot_and_reset_password_lifecycle`
    4. `tests/test_notifications_and_reminders.py::test_booking_confirmation_only_when_confirmed_and_deduplicated`
- **Permission & Auth Gaps:**
  - `backend/app/api/v1/ai.py:120` (`list_ai_action_logs`): uses `get_current_user` without `require_permission` or `require_owner_assistant_user`.
  - `backend/app/api/v1/dashboard.py` (`get_dashboard_summary`): uses `get_current_user` without a specific permission dependency.

---

## 7. Database Audit

- **ORM Models (`backend/app/models/`):** 19 files (`__init__.py` + 18 domain modules: `ai`, `appointment`, `audit`, `catalog`, `commission`, `customer`, `identity`, `inventory`, `loyalty`, `marketing`, `notification`, `payment`, `pricing`, `settings`, `staff`, `tenancy`, `wallet`, `whatsapp`).
- **SQL Scripts (`database/`):** 11 scripts (`01_extensions_and_helpers.sql` through `11_appointments_and_scheduling.sql`).
- **Alembic Migrations (`backend/migrations/versions/`):** Only **1** revision (`0001_foundational_tenancy_and_identity.py`).
- **Impact:** Schema provisioning for tables introduced after foundational tenancy/identity (pricing, payments, wallets, whatsapp, ai, marketing, loyalty, inventory, commissions, notifications) cannot be reproduced via `alembic upgrade head` alone.

---

## 8. Admin-to-Customer Synchronization Audit

| Admin Change | Customer Route Impact | Sync Mechanism | Status |
|---|---|---|---|
| Branch create/edit/hours/closures | `/`, `/book`, `/b/[branchSlug]/book` | `branch_service.py` calls `commit_and_invalidate(..., "public:branches", "availability:")` | **PASS** |
| Service add/edit/price/deactivate | `/`, `/book` | `catalog_service.py` calls `commit_and_invalidate(..., "public:catalog", "availability:")` | **PASS** |
| Staff profile/schedule/leave edit | `/`, `/book` | `staff_service.py` calls `commit_and_invalidate(..., "public:staff", "availability:")` | **PASS** |
| Appointment status / reschedule / cancel | `/account` | Live DB queries via `customer_portal.py` | **PASS** |
| Marketing promotions / special offers | `/` (`SpecialOffersSection`) | `frontend/app/page.tsx` passes `offers = []` | **FAIL (`BUG-005`)** |
| Customer testimonials / reviews | `/` (`TestimonialsSection`) | `frontend/app/page.tsx` uses static `APPROVED_TESTIMONIALS` | **NOT IMPLEMENTED (`BUG-011`)** |

---

## 9. Authentication & Security Findings

1. **Insecure Default Secrets (`BUG-003` — HIGH):** `backend/app/core/config.py:25,37,42` sets default `SECRET_KEY="dev-insecure-secret-key-change-in-production-min32chars"`, `JWT_SECRET="dev-insecure-jwt-secret-key-change-in-production"`, and `COOKIE_SECURE=False` without enforcing production validation at startup.
2. **Missing Role/Permission Guard on AI Logs (`BUG-004` — MEDIUM):** `GET /api/v1/ai/logs` (`backend/app/api/v1/ai.py:120`) allows any authenticated staff member to query AI action logs.
3. **Password Fingerprint Type Guard (`BUG-007` — MEDIUM):** `app/core/security.py:142` (`hashlib.sha256(token.encode("utf-8"))`) raises `TypeError` when `PasswordResetService.password_fingerprint` receives a non-string object.

---

## 10. Missing Features

1. **Dynamic Landing Page Offers & Reviews Sync:** `SpecialOffersSection` (`offers = []`) and `TestimonialsSection` (`APPROVED_TESTIMONIALS`) on `frontend/app/page.tsx` have no backend public endpoint or admin management UI for publishing offers/testimonials.
2. **Complete Alembic Migration History:** Migrations `0002+` for domain tables beyond tenancy/identity are missing from `backend/migrations/versions/`.

---

## 11. Complete Bug List with Severity

### BUG-001
1. **Unique Issue ID:** `BUG-001`
2. **Module & Page/Route:** Admin Navigation Shell (`/` mobile bottom bar across all `(dashboard)` routes)
3. **Feature or Button Tested:** Mobile bottom navigation buttons ("Calendar", "Clients", "Branches")
4. **Expected Behavior:** Tapping Calendar, Clients, or Branches navigates to `/appointments`, `/customers`, and `/branches`.
5. **Actual Behavior:** Links point to `/dashboard/appointments`, `/dashboard/customers`, and `/dashboard/branches`, resulting in Next.js 404 Not Found.
6. **Steps to Reproduce:** Open `frontend-admin` on a mobile viewport (`< lg`), tap Calendar, Clients, or Branches in the bottom navigation bar.
7. **Root Cause:** Hardcoded `/dashboard/*` prefix in mobile bottom nav hrefs while App Router `(dashboard)` is a route group (excluded from URL path).
8. **Relevant Files & Endpoints:** `frontend-admin/components/layout/dashboard-shell.tsx` (lines 485–513)
9. **Database Impact:** None
10. **Severity:** **HIGH**
11. **Recommended Fix:** Change mobile bottom nav `href` values to `/appointments`, `/customers`, and `/branches` (matching `NAV_ITEMS`).
12. **How Fix Should Be Tested:** Open admin on mobile viewport (`375x812`), tap every bottom nav tab, and verify HTTP 200 and active tab highlight.

### BUG-002
1. **Unique Issue ID:** `BUG-002`
2. **Module & Page/Route:** Database / Alembic Migrations
3. **Feature or Button Tested:** Database schema reproducibility via Alembic
4. **Expected Behavior:** `alembic upgrade head` creates all 18 domain model modules in PostgreSQL.
5. **Actual Behavior:** `backend/migrations/versions/` only contains `0001_foundational_tenancy_and_identity.py`.
6. **Steps to Reproduce:** Run `alembic upgrade head` against an empty database and inspect created tables.
7. **Root Cause:** Subsequent modules were applied via SQL scripts (`database/06`–`11`) or direct SQL without generating corresponding Alembic revisions.
8. **Relevant Files & Endpoints:** `backend/migrations/versions/0001_foundational_tenancy_and_identity.py`, `backend/app/models/*.py`
9. **Database Impact:** Fresh deployments via Alembic will fail on queries against unmigrated tables.
10. **Severity:** **HIGH**
11. **Recommended Fix:** Generate a consolidated baseline or incremental Alembic migration(s) matching `Base.metadata` and stamp existing environments.
12. **How Fix Should Be Tested:** Run `alembic upgrade head` on a clean PostgreSQL test DB and verify all 19 model modules exist.

### BUG-003
1. **Unique Issue ID:** `BUG-003`
2. **Module & Page/Route:** Security Configuration (`backend/app/core/config.py`)
3. **Feature or Button Tested:** Production secret & cookie security validation
4. **Expected Behavior:** Application refuses to boot in `APP_ENV=production` with default `dev-insecure-*` secrets or `COOKIE_SECURE=False`.
5. **Actual Behavior:** Default insecure `SECRET_KEY`, `JWT_SECRET`, and `COOKIE_SECURE=False` are accepted unconditionally.
6. **Steps to Reproduce:** Inspect `backend/app/core/config.py` lines 25, 37, 42 and `backend/app/main.py`.
7. **Root Cause:** Missing Pydantic `@model_validator` enforcing production secret strength and secure cookie flags.
8. **Relevant Files & Endpoints:** `backend/app/core/config.py` (L25, L37, L42), `backend/app/main.py`
9. **Database Impact:** None
10. **Severity:** **HIGH**
11. **Recommended Fix:** Add a startup/settings validator that raises `ValueError` if `APP_ENV == "production"` and default secrets or `COOKIE_SECURE=False` are set.
12. **How Fix Should Be Tested:** Unit test `Settings(APP_ENV="production")` with default secrets and assert validation error.

### BUG-004
1. **Unique Issue ID:** `BUG-004`
2. **Module & Page/Route:** Module J — WhatsApp & AI Receptionist (`GET /api/v1/ai/logs`)
3. **Feature or Button Tested:** Authorization on AI action log listing
4. **Expected Behavior:** Only users with `conversations.read` or owner/manager privileges can read organization-wide AI action logs.
5. **Actual Behavior:** Endpoint only checks `Depends(get_current_user)`, permitting any authenticated staff member to read all AI action logs.
6. **Steps to Reproduce:** Call `GET /api/v1/ai/logs` with a low-privilege staff token lacking `conversations.read`.
7. **Root Cause:** `get_current_user` used instead of `require_permission("conversations.read")` or `require_owner_assistant_user`.
8. **Relevant Files & Endpoints:** `backend/app/api/v1/ai.py` (L111–120)
9. **Database Impact:** Read-only exposure of `ai_action_logs`.
10. **Severity:** **MEDIUM**
11. **Recommended Fix:** Replace `Depends(get_current_user)` with `Depends(require_permission("conversations.read"))`.
12. **How Fix Should Be Tested:** Automated RBAC test asserting HTTP 403 for unprivileged staff and HTTP 200 for authorized roles.

### BUG-005
1. **Unique Issue ID:** `BUG-005`
2. **Module & Page/Route:** Admin-to-Customer Sync (`/` Customer Landing Page)
3. **Feature or Button Tested:** Special Offers / Featured Promotions section
4. **Expected Behavior:** Active promotional offers/campaigns configured in Admin appear dynamically on the customer landing page.
5. **Actual Behavior:** `frontend/app/page.tsx` passes `const offers: LandingOffer[] = []` to `SpecialOffersSection`, so no offers ever display.
6. **Steps to Reproduce:** Create an active promotional campaign/pricing offer in Admin `/marketing` or `/services` and load `/`.
7. **Root Cause:** No public promotions endpoint wired to `frontend/app/page.tsx`.
8. **Relevant Files & Endpoints:** `frontend/app/page.tsx`, `frontend/components/landing/SpecialOffersSection.tsx`
9. **Database Impact:** None
10. **Severity:** **MEDIUM**
11. **Recommended Fix:** Expose a read-only public active-offers endpoint (respecting public visibility flags) and fetch it in `frontend/app/page.tsx`.
12. **How Fix Should Be Tested:** Publish an active public offer in Admin and verify it renders in `SpecialOffersSection` with a prefilled booking link.

### BUG-006
1. **Unique Issue ID:** `BUG-006`
2. **Module & Page/Route:** Module A — Auth (`POST /api/v1/auth/forgot-password`)
3. **Feature or Button Tested:** Staff forgot-password test & dev OTP fallback
4. **Expected Behavior:** Automated test `test_staff_forgot_and_reset_password_flow` passes regardless of local `.env` `SMTP_HOST` configuration.
5. **Actual Behavior:** Pytest fails on `assert challenge["dev_otp"]` because `backend/.env` sets `SMTP_HOST=smtp.gmail.com`, suppressing `dev_otp`.
6. **Steps to Reproduce:** Run `python -m pytest tests/test_auth.py::test_staff_forgot_and_reset_password_flow`.
7. **Root Cause:** Test relies on default empty `SMTP_HOST` from settings without monkeypatching `SMTP_HOST=""` / email sender.
8. **Relevant Files & Endpoints:** `backend/tests/test_auth.py`, `backend/app/core/config.py`
9. **Database Impact:** None
10. **Severity:** **LOW**
11. **Recommended Fix:** Isolate test settings in `tests/conftest.py` or monkeypatch `SMTP_HOST=""` in `test_auth.py`.
12. **How Fix Should Be Tested:** Re-run `python -m pytest tests/test_auth.py` with `SMTP_HOST` set in `.env`.

### BUG-007
1. **Unique Issue ID:** `BUG-007`
2. **Module & Page/Route:** Module A/F — Customer Portal Auth (`backend/app/core/security.py`, `tests/test_customer_portal.py`)
3. **Feature or Button Tested:** Customer guest profile claim & forgot/reset password lifecycle
4. **Expected Behavior:** `test_customer_claim_existing_guest_profile_and_login` and `test_customer_forgot_and_reset_password_lifecycle` pass.
5. **Actual Behavior:** Both tests fail; `security.py:142` raises `TypeError: object supporting the buffer API required` when hashing a non-string mock `current_password_hash`.
6. **Steps to Reproduce:** Run `python -m pytest tests/test_customer_portal.py`.
7. **Root Cause:** Mocked customer objects / `password_fingerprint` receiving non-`str` values without coercion or proper mock fixture setup.
8. **Relevant Files & Endpoints:** `backend/app/core/security.py:142`, `backend/tests/test_customer_portal.py`
9. **Database Impact:** None in test; potential `TypeError` if non-string hash reaches `hash_token`.
10. **Severity:** **MEDIUM**
11. **Recommended Fix:** Ensure `password_fingerprint` coerces/validates `str` and fix mock attributes in `test_customer_portal.py`.
12. **How Fix Should Be Tested:** Re-run `python -m pytest tests/test_customer_portal.py`.

### BUG-008
1. **Unique Issue ID:** `BUG-008`
2. **Module & Page/Route:** Module K — Notifications (`backend/app/services/settings_service.py:94`)
3. **Feature or Button Tested:** Booking confirmation email & deduplication test
4. **Expected Behavior:** `test_booking_confirmation_only_when_confirmed_and_deduplicated` passes.
5. **Actual Behavior:** Fails with `AttributeError: 'coroutine' object has no attribute 'all'` at `settings_service.py:94`.
6. **Steps to Reproduce:** Run `python -m pytest tests/test_notifications_and_reminders.py`.
7. **Root Cause:** Test passes `AsyncMock` for `db` without configuring `db.execute` return value for `settings_service.py:94` (`org_res.scalars().all()`).
8. **Relevant Files & Endpoints:** `backend/app/services/settings_service.py:94`, `backend/tests/test_notifications_and_reminders.py`
9. **Database Impact:** None
10. **Severity:** **LOW**
11. **Recommended Fix:** Update mock `db.execute` setup in `test_notifications_and_reminders.py` to return a proper `MagicMock` result with `.scalars().all()`.
12. **How Fix Should Be Tested:** Re-run `python -m pytest tests/test_notifications_and_reminders.py`.

### BUG-009
1. **Unique Issue ID:** `BUG-009`
2. **Module & Page/Route:** Module K & M — Marketing (`/marketing`) & Commissions (`/commissions`)
3. **Feature or Button Tested:** Payout reference entry & campaign rejection note input
4. **Expected Behavior:** Accessible, theme-consistent modal dialog for optional text input.
5. **Actual Behavior:** Calls native browser `window.prompt(...)`, which blocks the main thread and breaks UI/mobile consistency.
6. **Steps to Reproduce:** Trigger payout batch mark-paid in `/commissions` or campaign reject in `/marketing`.
7. **Root Cause:** Quick inline `window.prompt` usage instead of shared `Dialog` component.
8. **Relevant Files & Endpoints:** `frontend-admin/app/(dashboard)/commissions/page.tsx:284`, `frontend-admin/app/(dashboard)/marketing/page.tsx:482`
9. **Database Impact:** None
10. **Severity:** **LOW**
11. **Recommended Fix:** Replace both `window.prompt` calls with controlled React `Dialog` modals.
12. **How Fix Should Be Tested:** Test payout & rejection flows on desktop and mobile in both light and dark modes.

### BUG-010
1. **Unique Issue ID:** `BUG-010`
2. **Module & Page/Route:** Admin Design System Showcase (`/design-system`)
3. **Feature or Button Tested:** Route access & permission gating
4. **Expected Behavior:** Development/UI showcase is either removed from production or gated behind admin permissions.
5. **Actual Behavior:** `/design-system` is publicly routable inside `(dashboard)` without `PermissionGate` and displays hardcoded `SAMPLE_USERS`.
6. **Steps to Reproduce:** Navigate directly to `/design-system` in `frontend-admin`.
7. **Root Cause:** UI showcase page left inside `(dashboard)` route group.
8. **Relevant Files & Endpoints:** `frontend-admin/app/(dashboard)/design-system/page.tsx`
9. **Database Impact:** None
10. **Severity:** **LOW**
11. **Recommended Fix:** Gate behind `roles.manage` or move/disable in production builds.
12. **How Fix Should Be Tested:** Verify non-admin roles cannot access `/design-system` or route returns 404 in production.

### BUG-011
1. **Unique Issue ID:** `BUG-011`
2. **Module & Page/Route:** Customer Landing Page (`/` — `TestimonialsSection`)
3. **Feature or Button Tested:** Customer reviews/testimonials display
4. **Expected Behavior:** Approved customer feedback is fetched from backend records (when review feature is enabled).
5. **Actual Behavior:** Static `APPROVED_TESTIMONIALS` array hardcoded in `frontend/app/page.tsx`.
6. **Steps to Reproduce:** Inspect `frontend/app/page.tsx` lines 34–55.
7. **Root Cause:** No customer review/testimonial table or admin approval API exists yet.
8. **Relevant Files & Endpoints:** `frontend/app/page.tsx`
9. **Database Impact:** None
10. **Severity:** **MISSING FEATURE**
11. **Recommended Fix:** Add customer review moderation model/API or mark `TestimonialsSection` clearly as curated static copy until reviews are built.
12. **How Fix Should Be Tested:** Submit and approve a review in Admin and verify it appears on `/`.

---

## 12. Blocked Tests & External Dependencies

| Integration | Current Config | Reason Blocked |
|---|---|---|
| Meta WhatsApp Cloud API | `WHATSAPP_PROVIDER=fake`, `WHATSAPP_ACCESS_TOKEN=""` | Live webhook signature & outbound WhatsApp delivery cannot be verified without Meta credentials. |
| Live LLM (OpenAI / Provider) | `LLM_PROVIDER=fake`, `LLM_API_KEY=""` | Live AI Receptionist & Owner Assistant reasoning cannot be verified without an API key. |
| Razorpay Payment Gateway | `PAYMENT_PROVIDER=fake`, `RAZORPAY_KEY_ID="rzp_test_placeholder"` | Live gateway checkout & webhook HMAC verification cannot be tested without real test keys. |
| Live SMTP Email Delivery | `SMTP_HOST=smtp.gmail.com` configured | Live email dispatch intentionally not executed during audit to avoid sending real external emails. |

---

## 13. Recommended Fixing Priority

1. **P0 (Immediate):** Fix `BUG-001` (broken mobile bottom nav links in `dashboard-shell.tsx`), `BUG-003` (production secret & `COOKIE_SECURE` validation in `config.py`), and `BUG-004` (RBAC guard on `/api/v1/ai/logs`).
2. **P1 (High):** Resolve `BUG-002` (complete Alembic migration history for all 18 domain models) and fix the 4 failing backend pytest cases (`BUG-006`, `BUG-007`, `BUG-008`) so CI achieves 100% pass rate.
3. **P2 (Medium):** Implement `BUG-005` (dynamic offers sync from Admin to landing page) and `BUG-009` (replace `window.prompt` with accessible modals).
4. **P3 (Low):** Address `BUG-010` (`/design-system` gating) and `BUG-011` (live testimonials/reviews module if desired).

---

## 14. Overall Application Readiness Assessment

- **Core Operations (Bookings, Services, Staff, Branches, Customers, Wallets, Inventory, Commissions, Reports):** **Strong & Production-Capable Architecture** — clean FastAPI + Async SQLAlchemy structure, GiST double-booking protection, branch-scoped RBAC, cache invalidation to customer portal, and 0 TypeScript errors across both Next.js frontends.
- **Current Readiness Status:** **Staging / Pre-Production Ready (Conditional)** — Resolve **P0/P1** items (`BUG-001` through `BUG-004` + 4 pytest failures) and configure live Razorpay, Meta WhatsApp, and LLM credentials before production launch.
