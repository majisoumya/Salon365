# Salon360 — Step 29 Integration QA & Security Review Report

> **Audit Scope:** Steps 1–28 implemented backend (`FastAPI`, SQLAlchemy Async, PostgreSQL/Supabase) and frontend (`Next.js 14` App Router, TypeScript) modules, RBAC policies, payment/WhatsApp webhooks, AI Receptionist, Owner AI Assistant, financial ledgers, and schema/migration state.
>
> **Important Disclaimer (No Security Certification):** This review does **not** certify Salon360 as penetration-tested, compliance-certified (e.g., SOC 2, ISO 27001, GDPR, PCI DSS SAQ-A formal attestation), or production-ready without completing the **Residual Risks** and **Pre-Production Blockers** in Sections 5 and 6 below.

---

## 1. Executive Summary

- **Test & Build Posture After Step 29 Fixes:**
  - Backend unit/integration suite: **204 passed, 0 failed** (`7 warnings`) across 28 test modules (`python -m pytest backend/tests/ -q`), including **4 new security regression tests** in [`backend/tests/test_security_qa_regression.py`](../backend/tests/test_security_qa_regression.py). Note: these tests are predominantly unit/service/ASGI tests using mocked DB sessions or test doubles alongside Alembic schema discovery tests.
  - Live Supabase E2E workflow script (`verify_step29_e2e.py`): **10/10 core workflows passed** against live Supabase PostgreSQL (`exit code 0`), verifying public booking creation, PostgreSQL GiST double-booking exclusion (`409`), advance payment link + HMAC-signed webhook confirmation + duplicate webhook idempotency, timezone-aware reminder scheduling, policy-driven cancellation + wallet credit carry-forward, signed WhatsApp webhook ingestion, AI receptionist response + 2-step booking confirmation gate, Owner dashboard/AI assistant, receptionist refund `403` enforcement, and cross-branch `403` isolation.
  - Backend syntax/bytecode compilation: `python -m compileall -q backend/app backend/tests` **passed (`exit code 0`)**.
  - Frontend TypeScript check: `npm --prefix frontend run typecheck` (`tsc --noEmit`) **passed (`exit code 0`)**.
  - Frontend production build: `npm --prefix frontend run build` (`next build`, Next.js `14.2.35`) **passed (`exit code 0`, 24 App Router routes compiled)**.
  - **Linting / Static Analysis Gaps:** `npm --prefix frontend run lint` (`next lint`) **failed (`exit code 1`)** because `.eslintrc.json` is not configured (launches interactive setup prompt). `python -m ruff check backend/app` **failed (`exit code 1`)** because `ruff` (and `mypy` from `backend/pyproject.toml` `[project.optional-dependencies].dev`) are not installed in the host Python `3.11.9` environment.

- **Critical / High Issues Found & Remediated in Step 29 (`4 High`):**
  1. **`F-01` (High — Auth DoS / Crash):** Failed-login lockout referenced missing settings (`LOGIN_MAX_ATTEMPTS`), causing an `AttributeError` crash on the 5th failed password attempt instead of locking the account. **Fixed & regression-tested.**
  2. **`F-02` (High — Privilege Escalation):** Payment offline settlement accepted `appointments.write` and refund initiation accepted `payments.record` (held by receptionists) instead of `payments.refund`. **Fixed & regression-tested.**
  3. **`F-03` (High — Cross-Branch Tenant Bypass):** Branch authorization only checked path/header branch IDs, missing query-parameter `?branch_id=...` checks, unguarded single-entity appointment/payment/cancellation lookups, and unscoped list queries. **Fixed & regression-tested.**
  4. **`F-04` (High — Webhook Secret Fallback & Active Sandbox Mode):** Payment webhook handler fell back to hardcoded `"test_webhook_secret_key_123"` and permitted `test_mode` webhooks regardless of environment/provider configuration. **Fixed to fail closed in production or live Razorpay mode & regression-tested.**

---

## 2. Verification Matrix (Post-Fix Results)

| Check | Command | Scope & Mode | Result | Notes / Limitations |
| :--- | :--- | :--- | :--- | :--- |
| Backend Test Suite | `python -m pytest backend/tests/ -q` | 28 modules, 204 tests (mocked/ASGI unit & integration) | **PASSED (204/204)** | 7 warnings (`python_multipart`, `AsyncMock` `db.add` coroutine warning in mock unit tests, `argon2.__version__`, `alembic` `path_separator`). Executed outside Windows sandbox (`BypassSandbox: true`) because ASGI `TestClient` hangs in standard Windows sandbox. |
| Step 29 Regression Tests | `backend/tests/test_security_qa_regression.py` | 4 async tests (`F-01`..`F-04`) | **PASSED (4/4)** | Part of the 204-test run above. |
| Live Supabase E2E | `python -u .../verify_step29_e2e.py` | 10 workflows against live Supabase PostgreSQL | **PASSED (10/10, exit 0)** | Initial AI `create_booking` run tripped the default `10.0s` tool timeout over remote cross-region Supabase (`timeout_seconds=30.0` passed cleanly). `audit_logs` and `wallet_transactions` append-only DB triggers verified active (`DELETE` rejected by PostgreSQL). Synthetic QA bookings cancelled & soft-deleted cleanly in cleanup. |
| Backend Bytecode Compile | `python -m compileall -q backend/app backend/tests` | All backend Python files | **PASSED (exit 0)** | — |
| Frontend Type Check | `npm --prefix frontend run typecheck` | All frontend `.ts`/`.tsx` via `tsc --noEmit` | **PASSED (exit 0)** | Zero TypeScript errors across 24 routes. |
| Frontend Prod Build | `npm --prefix frontend run build` | Next.js `14.2.35` optimized production build | **PASSED (exit 0)** | Built 24 App Router routes (`BypassSandbox: true`; Windows sandbox hit transient `EPERM mkdir .next`). |
| Frontend ESLint | `npm --prefix frontend run lint` | `next lint` | **FAILED (exit 1)** | `.eslintrc.json` is absent; triggers interactive ESLint setup prompt instead of non-interactive linting. |
| Backend Ruff / Mypy | `python -m ruff check backend/app` | Static lint/type check | **FAILED (exit 1)** | `No module named ruff` in host Python `3.11.9`; `ruff`/`mypy` in `[project.optional-dependencies].dev` not installed. |

---

## 3. Core Workflows Verified

All 10 workflows below ran end-to-end against live Supabase PostgreSQL in `verify_step29_e2e.py` (`exit code 0`), alongside unit/integration coverage in `backend/tests/`:

1. **Customer Public Self-Booking:** `PublicBookingService.create_booking` created booking `f906b974-4182-43b4-8cb6-f6659aa87d26` with server-computed pricing and slot bounds.
2. **Availability Engine & Conflict Blocking:** `BookingService.create_appointment` on an overlapping staff slot raised a conflict error (`conflict_blocked=True`) backed by availability checks and PostgreSQL GiST exclusion constraints (`btree_gist`).
3. **Payment Link + Signed Webhook + Idempotency:** `PaymentService.create_advance_payment_link` + HMAC-SHA256-signed `payment_link.paid` webhook settled payment (`status="processed"`), confirmed the appointment, and ignored duplicate delivery (`status="ignored_duplicate"`).
4. **Timezone-Aware Reminders:** `NotificationService.schedule_appointment_reminders` scheduled 2 reminder notifications (`reminders=2`) converted from branch local time to UTC.
5. **Cancellation & Wallet Credit Carry-Forward:** `CancellationService.process_cancellation` released stylist slots and credited the customer wallet (`outcome="wallet_credit"`). PostgreSQL rejected `DELETE FROM wallet_transactions`, verifying ledger immutability.
6. **Signed WhatsApp Inbound Enquiry:** `WhatsAppService.process_webhook` verified HMAC `X-Hub-Signature-256` header over raw payload bytes (`messages_processed=1`).
7. **AI Receptionist & Two-Step AI Booking Action:**
   - `ReceptionistService.handle_turn` answered grounded enquiry (`status="ok"`, `guardrail_passed=True`).
   - `execute_receptionist_tool`: `get_available_slots` issued HMAC-signed `slot_token`; `prepare_booking` created `AIPendingAction`; same-turn `create_booking` failed closed with `CONFIRMATION_REQUIRED`; next-turn `create_booking` succeeded (`appointment_id=3a72b5f0-afb3-4f0d-b4fa-bb9fa68ec18b`).
   - **Latency Observation:** Remote transcontinental Supabase round-trips caused `create_booking` to exceed the default `10.0s` tool timeout before completing cleanly with `timeout_seconds=30.0`.
8. **Owner Dashboard & AI Business Assistant:** `ReportingService.get_overview_report` and `OwnerAssistantService.handle_chat` returned database-backed metrics cleanly (`owner_ov_bookings=1`, `owner_ai=ok`).
9. **Staff RBAC Enforcement:** Receptionist calling `PaymentService.initiate_refund` was blocked with `HTTP 403` (`rbac_refund_blocked=True`). Unit tests in `test_rbac.py`, `test_payment_gateway.py`, `test_owner_assistant.py`, and `test_security_qa_regression.py` verify additional role boundaries.
10. **Multi-Branch Isolation:** Branch-A-scoped receptionist calling `ReportingService.get_overview_report` for Branch B was blocked with `HTTP 403` (`branch_isolated=True`). `test_f03_query_param_and_entity_cross_branch_isolation` verifies HTTP router-level `403` enforcement for query `?branch_id=...` and cross-branch entity IDs.

---

## 4. Security Architecture & Control Review

| Security Domain | Observed Controls | Gaps / Residual Exposure |
| :--- | :--- | :--- |
| **Authentication & Sessions** | Argon2id password hashing (`memory_cost=65536, time_cost=3, parallelism=4`) with constant-time dummy verification on unknown users (`auth_service.py`). Short-lived `HS256` JWTs (`15m` default `ACCESS_TOKEN_TTL_MINUTES`), single-use SHA-256-hashed refresh token rotation (`7d` TTL), token-reuse revocation across all user sessions, and `5`-attempt lockout (`F-01` fixed). Frontend supports idle/absolute session expiry. | `POST /auth/login` and `/auth/refresh` set an `HttpOnly`, `SameSite=Lax` cookie (`path=/api/v1/auth`) AND return `refresh_token` in JSON body (`R-03`). `COOKIE_SECURE` defaults to `False` (`R-03`). |
| **Authorization (RBAC)** | DB-backed permissions (`roles`, `user_role_assignments`) cached in `UserSummary`. Sensitive mutations (`payments.refund`, `payments.record`, AI assistant owner/manager checks, inventory & commission controls) gated by `require_permission` / `require_role`. | Pre-Step-29 mismatches on offline payments & refunds remediated in `F-02`. Must ensure new routes follow `require_permission` + branch-scope checks. |
| **Tenant & Branch Isolation** | Multi-branch assignments resolved per permission via `resolve_allowed_branch_ids` / `enforce_branch_access`. `require_permission` and `require_role` now inspect path (`branch_id`, `b`), query (`branch_id`), and `X-Branch-ID` header (`F-03` fixed). Appointments, cancellations, and payments verify branch membership on reads/writes. | PostgreSQL Row-Level Security (RLS) policies are not relied upon as primary enforcement — tenant isolation depends on FastAPI service/dependency filtering, making thorough unit testing essential for any future queries. |
| **Input Validation** | Strict Pydantic v2 schemas across API inputs and AI tool schemas (`ConfigDict(extra="forbid")` on AI tool inputs prevents `organization_id`/`branch_id` injection). | Frontend/API error responses strip stack traces in non-debug mode via RFC 7807 `ErrorResponse`. |
| **Webhook Security** | WhatsApp Meta webhook enforces `X-Hub-Signature-256` HMAC over raw request bytes (`whatsapp.py`); payment webhook verifies HMAC signature over raw bytes (`razorpay_provider.py`, `payment_service.py`) and fails closed when secret is missing or `test_mode` is disabled (`F-04` fixed). Sandbox routes reject non-fake modes. | WhatsApp webhook still permits dev secret fallback `"dev-wa-app-secret-123"` only when `WHATSAPP_PROVIDER == "fake"` (`R-03`); ensure `WHATSAPP_PROVIDER="meta_cloud"` and real `WHATSAPP_APP_SECRET` in production. |
| **Idempotency** | `webhook_events` unique `(provider, event_id)` deduplicates payment and WhatsApp callbacks. Bookings, refunds, notifications (`dedupe_key`), AI turns, and inventory/commission entries enforce database uniqueness and idempotency keys. | Out-of-order payment webhooks and amount mismatches create `PaymentReconciliationException` rows instead of silently mutating amounts. |
| **Rate Limiting** | AI Receptionist enforces `20` inbound messages/minute per conversation (`DB` + state) and `MAX_DAILY_AI_BOOKINGS_PER_PHONE = 5`. Login enforces account lockout after `5` wrong passwords (`15m`). | No FastAPI middleware / Redis rate limiter on public HTTP endpoints (`POST /auth/login`, `POST /public/bookings`, `GET /wallets/public/eligibility`, `POST /payments/advance-link`) (`R-02`). Relies on edge WAF/reverse proxy. |
| **Secret Exposure & PII** | AI tool logs mask PII and sign slot tokens with HMAC-SHA256 (`SLOT_TOKEN_TTL_SECONDS = 900`). Webhook payloads redact customer phone/text in `WebhookEvent`. Config enforces minimum key lengths when set non-empty (`test_config.py`). | `SECRET_KEY` and `JWT_SECRET` retain insecure dev fallback strings if env vars are omitted in production (`R-03`). Unauthenticated `GET /api/v1/wallets/public/eligibility` leaks `customer_id` + wallet balance by phone (`R-01`). |
| **Audit & Financial Integrity** | `audit_logs` and `wallet_transactions` enforce PostgreSQL `DELETE`/`UPDATE` rejection triggers (verified live on Supabase). Payments remain hosted-only (no raw card storage; PCI SAQ-A posture). Revenue reports separate `booked`, `recognized`, `collected`, `refunds`, and `outstanding`. Historical commissions use immutable adjustment records. | `GET /api/v1/wallets/public/eligibility` and unauthenticated `POST /api/v1/payments/advance-link` (`R-01`, `R-06`) warrant post-MVP OTP verification / signed booking tokens. |
| **Database Migrations** | `backend/migrations/env.py` and initial `0001_foundational_tenancy_and_identity.py` discover Alembic properly (`test_migration.py`). | Schema evolution after Step 2 (`database/01..11_*.sql` and 11 `backend/scripts/init_*.py` scripts) bypassed `backend/migrations/versions/` (`R-04`), creating migration drift across environments. |

---

## 5. Findings Register

### A. Resolved High-Severity Findings (Fixed & Regression-Tested in Step 29)

| ID | Severity | Affected Files | Finding Description | Remediation & Evidence |
| :--- | :--- | :--- | :--- | :--- |
| **`F-01`** | **High** | `backend/app/core/config.py`, `backend/app/services/auth_service.py` | `AuthService.authenticate` referenced `settings.LOGIN_MAX_ATTEMPTS`, which did not exist on `Settings`, causing `AttributeError` (HTTP `500`) on the 5th failed login instead of locking the account. | Added `LOGIN_MAX_ATTEMPTS: int = 5` and `LOGIN_LOCKOUT_MINUTES: int = 15` to `Settings`; verified with `test_f01_failed_login_lockout_sets_locked_until_without_attribute_error`. |
| **`F-02`** | **High** | `backend/app/api/v1/payments.py` | `POST /payments/record-offline` only required `appointments.write` and `POST /payments/{id}/refund` only required `payments.record` (granted to receptionists), enabling unauthorized refund initiation and bypassing permission separation. | Updated endpoints to require `payments.record` and `payments.refund` respectively, matching seeded RBAC (`owner`/`branch_manager` only for refunds). Passed `user` into payment reads. Verified via `test_f02_receptionist_cannot_initiate_refund_requires_payments_refund`. |
| **`F-03`** | **High** | `backend/app/core/deps.py`, `backend/app/api/v1/appointments.py`, `cancellations.py`, `booking_service.py`, `cancellation_service.py`, `payment_service.py` | `require_permission`/`require_role` missed `?branch_id=...` query params; single-entity appointment, payment, and cancellation routes/services did not consistently verify branch access or filter list queries to allowed branches. | Added `_extract_request_branch_uuids`, `resolve_allowed_branch_ids`, and `enforce_branch_access` in `deps.py`; enforced branch authorization across appointment, cancellation, and payment reads/mutations/lists. Verified via `test_f03_query_param_and_entity_cross_branch_isolation` and live E2E. |
| **`F-04`** | **High** | `backend/app/services/payment/payment_service.py` | `process_webhook` fell back to `"test_webhook_secret_key_123"` when no secret was provided and accepted `provider_name="test_mode"` regardless of environment or configured gateway. | Blocked `test_mode` webhooks (`403 SANDBOX_DISABLED`) when `APP_ENV == "production"` or `PAYMENT_PROVIDER == "razorpay"`, and required configured `RAZORPAY_WEBHOOK_SECRET` (`503 WEBHOOK_SECRET_NOT_CONFIGURED`). Verified via `test_f04_webhook_fails_closed_without_secret_and_disables_test_mode_in_production`. |

---

### B. Open Residual Risks (Documented — Requires Pre-Production Action or Acceptance)

| ID | Severity | Area | Description & Impact | Recommended Action |
| :--- | :--- | :--- | :--- | :--- |
| **`R-01`** | **Medium** | `GET /api/v1/wallets/public/eligibility` (`wallets.py`, `frontend/app/book/page.tsx`) | Unauthenticated endpoint accepts `branch_id` + `phone` and returns `customer_id` UUID and `available_balance`, exposing customer existence and wallet balance to phone-number enumeration. Kept compatible because `/book` auto-apply wallet toggle calls it before checkout. | Gate public wallet eligibility/redemption behind short-lived SMS/WhatsApp OTP verification and strict per-IP/phone rate limiting. |
| **`R-02`** | **Medium** | Public & Auth HTTP Endpoints (`auth.py`, `public_booking.py`, `payments.py`, `wallets.py`) | No application-level IP/account HTTP rate limiter or CAPTCHA/bot mitigation on login, public bookings, wallet eligibility, or payment link endpoints (only login bad-password lockout and AI WhatsApp per-conversation cap exist). | Enforce rate limiting (`429`) at Cloudflare/Nginx/API Gateway and add Redis-backed FastAPI rate limiting (`slowapi`/custom middleware) on auth/public routes. |
| **`R-03`** | **Medium** | Production Secrets & Cookie Config (`config.py`, `auth.py`, `whatsapp_service.py`) | `SECRET_KEY` and `JWT_SECRET` have `dev-insecure-...` default values; `COOKIE_SECURE` defaults to `False`; `auth.py` returns `refresh_token` in JSON body alongside `HttpOnly` cookie; `WhatsAppService` allows a dev secret fallback only when `WHATSAPP_PROVIDER == "fake"`. | Enforce startup fail-closed validation when `APP_ENV=production` (`SECRET_KEY`, `JWT_SECRET` != defaults, `COOKIE_SECURE=True`, `PAYMENT_PROVIDER=razorpay`, `WHATSAPP_PROVIDER=meta_cloud`, real secrets set). Remove JSON `refresh_token` body if non-browser API clients are not required. |
| **`R-04`** | **Medium** | Database Migrations (`backend/migrations/versions/`, `database/`, `backend/scripts/`) | Only `0001_foundational_tenancy_and_identity.py` exists in Alembic; Tables/indexes for Steps 3–28 were applied via `database/*.sql` and `backend/scripts/init_*.py` scripts. | Generate a consolidated Alembic baseline revision (`alembic revision --autogenerate` + GiST exclusion/trigger SQL) and remove ad-hoc schema setup from CI/CD deploys. |
| **`R-05`** | **Low** | Lint & Static Typing Tooling (`frontend/`, `backend/pyproject.toml`) | `npm --prefix frontend run lint` fails (`exit 1`) without `.eslintrc.json`; `ruff` and `mypy` are not installed in the runtime environment. | Add non-interactive ESLint config (`next/core-web-vitals`) and run `ruff`, `mypy`, and `next lint` as required CI checks. |
| **`R-06`** | **Low** | Unauthenticated Advance Link Creation (`POST /api/v1/payments/advance-link`) | Uses `get_optional_current_user` so `/book` checkout can generate deposit links from `appointment_id` UUID without login; relies on UUIDv4 unpredictability and server-computed amount. | Issue short-lived HMAC-signed booking checkout tokens from `PublicBookingService.create_booking` and require them on unauthenticated `/payments/advance-link` and cancellation requests. |
| **`R-07`** | **Low** | AI Tool Timeout Over Remote DB (`backend/app/services/ai/tools.py`) | Default `timeout_seconds=10.0` in `execute_receptionist_tool` timed out during `create_booking` when executing sequential queries across transcontinental Supabase pooler latency (succeeded cleanly with `30.0s`). | Co-locate FastAPI workers with the PostgreSQL region and consider increasing booking mutation tool timeout to `15–20s`. |

---

## 6. Pre-Production Checklist

Before deploying Salon360 to production or treating it as launch-ready:

1. **Secrets & Environment Validation (`R-03`):** Generate high-entropy `SECRET_KEY` and `JWT_SECRET`; set `APP_ENV=production`, `COOKIE_SECURE=True`, `PAYMENT_PROVIDER=razorpay`, `WHATSAPP_PROVIDER=meta_cloud`, non-empty `RAZORPAY_KEY_ID`/`RAZORPAY_KEY_SECRET`/`RAZORPAY_WEBHOOK_SECRET`, and `WHATSAPP_APP_SECRET`. Add a production startup assertion refusing insecure defaults.
2. **Perimeter & App Rate Limiting (`R-02`):** Configure WAF + application rate limiting on `/api/v1/auth/*`, `/api/v1/public/*`, `/api/v1/wallets/public/*`, and webhook routes.
3. **Public Wallet & Checkout Token Hardening (`R-01`, `R-06`):** Add OTP challenge before disclosing wallet balance on `/book`, and bind unauthenticated payment links to signed booking checkout tokens.
4. **Migration Consolidation (`R-04`):** Replace manual `init_*.py` scripts with verified Alembic migrations tested end-to-end against a blank PostgreSQL database (including `btree_gist` and append-only triggers on `audit_logs` and `wallet_transactions`).
5. **CI Lint/Static Gates (`R-05`):** Commit `.eslintrc.json`, install `ruff` and `mypy`, and enforce all checks + real-browser Playwright E2E + external security penetration testing prior to public traffic.
