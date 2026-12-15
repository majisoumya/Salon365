# Branch Manager Eight Modules — Functional Audit

**Date:** 2026-12-13  
**Portal:** `frontend-branch-manager`  
**Modules Audited:** Inventory, Billing & Register, Wallets, WhatsApp Inbox, Marketing, Commissions, Reports, Branch Settings

---

## 1. Module-by-Module Pre-Fix Audit Findings

| # | Sidebar Module | Route | Permissions | Pre-Fix Status | Root Cause / Missing Functionality |
|---|---|---|---|---|---|
| 1 | Inventory | `/inventory` | `inventory.manage` | PARTIALLY WORKING | Missing summary KPIs, `low_stock_only` filter, product metadata edit (`PATCH /products/{id}`), and transaction history (`GET /branches/{id}/transactions`). |
| 2 | Billing & Register | `/payments` | `payments.read`, `payments.record`, `payments.refund` | NOT IMPLEMENTED (Stub) | Used bare `BranchModuleShell` with no KPIs, no offline counter payment recording (`POST /payments/record-offline`), no verify/refund actions, and no receipt print modal. |
| 3 | Wallets | `/wallets` | `wallet.read`, `wallet.adjust`, `wallet.extend` | NOT IMPLEMENTED (Stub) | Used bare `BranchModuleShell` without liability dashboard, customer wallet lookup, immutable ledger view, manual credit/debit adjustment, or lot expiry extension. |
| 4 | WhatsApp Inbox | `/inbox` | `conversations.read`, `conversations.reply` | NOT IMPLEMENTED (Stub) | Used bare `BranchModuleShell` without conversation list, status/search filters, message thread view, or 24h-window reply dispatch (`POST /whatsapp/send`). |
| 5 | Marketing | `/marketing` | `marketing.manage` | NOT IMPLEMENTED (Stub) | Used bare `BranchModuleShell` without campaigns, audience opt-in preview (`POST /campaigns/{id}/preview`), draft creation, segments, or retention rules view. |
| 6 | Commissions | `/commissions` | `commissions.view`, `commissions.manage` | NOT IMPLEMENTED (Stub) | Used bare `BranchModuleShell` without commission summary cards, staff-wise breakdown, approve/mark-paid workflow, or CSV export (`GET /commissions/export`). |
| 7 | Reports | `/reports` | `reports.view`, `reports.finance` | PARTIALLY WORKING | Called non-existent `/reports/staff-utilization`; lacked `/reports/staff-performance`, `/reports/services`, `/reports/cancellations`, custom date range, and CSV export (`GET /reports/export`). |
| 8 | Branch Settings | `/settings` | `settings.manage` | PASS (after prior fix) | Profile, Weekly Hours, Closures, and Operational Policies (`{ settings: settingsJson }`) connected to backend `/branches/{id}*`. |

---

## 2. Permission & Branch Isolation Findings

- All 8 sidebar items in `frontend-branch-manager/app/(portal)/layout.tsx` filter dynamically via `hasPermission(perm, activeBranch?.id)`.
- Backend endpoints enforce `require_permission(...)` and branch scoping (`branch_id` / `X-Branch-ID` / `UserSummary.can_access_branch`).
- Owner-only global credentials, organization-wide settings, and role-permission matrix controls remain excluded from Branch Manager UI and APIs.
