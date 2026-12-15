# Salon360 Role Portals — Development Tracker

| Phase | Scope | Status | Key Deliverables |
| :---: | :--- | :---: | :--- |
| **1** | Architecture Audit | **DONE** | `docs/ROLE_PORTALS_ARCHITECTURE_AUDIT.md`, monorepo & permission mapping |
| **2** | Multi-Portal Structure & Shared Kit | **DONE** | `frontend-owner`, `frontend-branch-manager`, `frontend-receptionist`, `frontend-stylist`, `packages/portal-shared` |
| **3** | Unified Auth & Role Entry Points | **DONE** | Individual logins, server-verified role/portal guards, wrong-portal denial |
| **4** | Central Permission Registry | **DONE** | `backend/app/core/permissions.py` (30/24/10/3), `user_permissions`, `docs/ROLE_PERMISSION_MATRIX.md` |
| **5** | Owner Permission Management & Live Sync | **DONE** | `/roles` Users & Access, overrides, status toggle, `X-Permission-Version`, 15s/focus sync |
| **6** | Branch Manager Shell & Dashboard | **DONE** | Dynamic sidebar, `/dashboard` branch KPIs, 14 guarded routes, `PortalShell` profile/notifs |
| **7** | Branch Manager Operational Workflows | **DONE** | `/settings`, `/services`, `/staff`, `/customers`, `/appointments`, `/inventory`, `/reports`, `/team-access` |
| **8** | Receptionist Shell & Dashboard | **DONE** | Dynamic 10-permission sidebar, `/desk` queue & customer lookup, guarded routes |
| **9** | Receptionist Front-Desk Workflows | **DONE** | Live `/availability` booking, rescheduling, cancellations, customer registration, counter payments |
| **10** | Stylist Shell & Dashboard | **DONE** | Dynamic 3-permission sidebar, `/schedule`, `/commissions`, own-record `BookingService` scoping |
| **11** | Stylist Day-to-Day Workflows | **DONE** | Service details, PII minimization (`customer_phone` masked), `in_service`/`completed` transitions |
| **12** | Cross-Portal Data Synchronization | **DONE** | `backend/tests/test_cross_portal_sync.py`, `docs/CROSS_PORTAL_DATA_SYNC_REPORT.md` |
| **13** | UI & Accessibility Polish | **DONE** | `focus-visible` rings, `Escape` key & ARIA modal/menu support, `docs/ROLE_PORTALS_UI_VERIFICATION_REPORT.md` |
| **14** | Independent QA & Security Audit | **DONE** | `docs/ROLE_PORTALS_QA_REPORT.md` (232/233 full pytest, 43/43 RBAC/sync pytest, all 5 Next.js builds green) |
| **15** | Production Deployment & Handover | **DONE** | `docs/ROLE_PORTALS_DEPLOYMENT_GUIDE.md`, `docs/ROLE_PORTALS_USER_GUIDE.md`, awaiting Owner sign-off |
