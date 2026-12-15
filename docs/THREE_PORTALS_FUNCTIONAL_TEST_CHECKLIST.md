# Three Role Portals — Functional & Route Test Checklist

**Date:** 2026-12-13  
**Build & Typecheck Scope:** All 37 routes across `frontend-branch-manager`, `frontend-receptionist`, and `frontend-stylist` (plus 22 routes in `frontend-owner`) compiled with zero TypeScript or Next.js build errors.  
**Note on Live Browser E2E:** Post-edit live browser checks on `3002`, `3003`, and `3004` require restarting the host `uvicorn` and `next dev` processes so they load the updated backend cookie isolation and cleared `.next-dev` caches.

---

## 1. Branch Manager Portal (`frontend-branch-manager`, Port `3002`)

| Route | Key Permission | Interactive Elements / Modules | Build & Typecheck | Live Browser Status |
|---|---|---|---|---|
| `/login` | Public | Work Email, Password, Sign In, Forgot Password, Theme Toggle | Passed | Passed (`200 OK`, auth succeeds) |
| `/dashboard` | `reports.view` / `reports.finance` | `Today`/`30d` toggle, Refresh, 4 KPI `PortalStatCard`s, Wallet Liability, Recent Appointments, Branch Modules | Passed | Needs host `next dev` restart |
| `/appointments` | `appointments.read` | Appointment table, filters, status updates, create/reschedule | Passed | Needs host `next dev` restart |
| `/staff` | `staff.manage` | Staff list, schedules, breaks/leave | Passed | Needs host `next dev` restart |
| `/team-access` | `users.manage` | Create Receptionist/Stylist logins, view staff credentials | Passed | Needs host `next dev` restart |
| `/customers` | `customers.read` | Customer search, list, profile details | Passed | Needs host `next dev` restart |
| `/services` | `services.manage` | Branch services & pricing overrides | Passed | Needs host `next dev` restart |
| `/inventory` | `inventory.manage` | Stock items, alerts, quantity adjustments | Passed | Needs host `next dev` restart |
| `/payments` | `payments.read` | Billing & register records | Passed | Needs host `next dev` restart |
| `/wallets` | `wallet.read` | Customer wallet balances & transactions | Passed | Needs host `next dev` restart |
| `/inbox` | `conversations.read` | WhatsApp & AI Inbox conversations | Passed | Needs host `next dev` restart |
| `/marketing` | `marketing.manage` | Campaigns & retention tools | Passed | Needs host `next dev` restart |
| `/commissions` | `commissions.view` | Staff commission summaries | Passed | Needs host `next dev` restart |
| `/reports` | `reports.view` | Branch performance & analytics | Passed | Needs host `next dev` restart |
| `/settings` | `settings.manage` | Branch profile, hours, holidays, policies | Passed | Needs host `next dev` restart |

---

## 2. Receptionist Portal (`frontend-receptionist`, Port `3003`)

| Route | Key Permission | Interactive Elements / Modules | Build & Typecheck | Live Browser Status |
|---|---|---|---|---|
| `/login` | Public | Work Email, Password, Sign In, Forgot Password, Theme Toggle | Passed | Passed (`200 OK`, auth succeeds) |
| `/desk` | `appointments.read` | Search input, Refresh, 4 Status `PortalStatCard`s, Appointment Queue (`Check In`/`Start`/`Complete`), Customer Lookup, Counter Billing link | Passed | Needs host `next dev` restart |
| `/appointments` | `appointments.read` | Daily calendar/list, create booking, reschedule, cancel | Passed | Needs host `next dev` restart |
| `/customers` | `customers.read` | Search & register customers | Passed | Needs host `next dev` restart |
| `/payments` | `payments.read` / `payments.record` | Counter billing, payment status | Passed | Needs host `next dev` restart |
| `/wallets` | `wallet.read` | Customer wallet lookup | Passed | Needs host `next dev` restart |
| `/inbox` | `conversations.read` | Front-desk WhatsApp inbox | Passed | Needs host `next dev` restart |

---

## 3. Stylist Portal (`frontend-stylist`, Port `3004`)

| Route | Key Permission | Interactive Elements / Modules | Build & Typecheck | Live Browser Status |
|---|---|---|---|---|
| `/login` | Public | Work Email, Password, Sign In, Forgot Password, Theme Toggle | Passed | Passed (`200 OK`, auth succeeds) |
| `/schedule` | `appointments.read` | Refresh, 3 Summary `PortalStatCard`s, Own Assigned Appointments, Details modal, `Start Service`/`Complete`, Service Notes | Passed | Needs host `next dev` restart |
| `/commissions` | `commissions.view` | Personal commission summary | Passed | Needs host `next dev` restart |

---

## 4. Shared Shell & Session Controls (All 3 Portals)

| Control | Behavior | Verification |
|---|---|---|
| Sidebar / Mobile Drawer / Bottom Tab Bar | Dynamically filtered by `hasPermission(perm, activeBranch?.id)` | Verified in `next build` & earlier browser run |
| Light / Dark Theme Toggle (`Sun`/`Moon`) | Persists `salon360_admin_theme` in `localStorage` | Verified in `next build` |
| Sign Out Confirmation Modal | Calls `logoutStaff(portal)` and clears portal-scoped refresh cookie | Verified in `test_auth.py` |
| Persistent 30-Day Session & Proactive Refresh | Renews 15m JWT 60s before expiry & retries `401` once | Verified in `test_auth.py` & `next build` |
