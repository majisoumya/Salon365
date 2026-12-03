# Salon360 Metrics Definitions, Formulas & Reporting Boundaries

**Version:** Step 27 (Production Database Analytics)  
**Scope:** Multi-branch salon operations, financial ledger reconciliation, deposit & cancellation accounting, customer wallet liability, staff performance, service mix, and client retention trends.

---

## 1. Core Principles

1. **Zero Simulated or Extrapolated Metrics**: Every figure returned by `/api/v1/dashboard/summary` and `/api/v1/reports/*` is aggregated directly from PostgreSQL tables (`appointments`, `appointment_services`, `payments`, `refunds`, `cancellation_records`, `wallets`, `wallet_transactions`, `staff`, `staff_schedules`, `staff_commissions`, `services`, `service_categories`, `customers`, `audit_logs`).
2. **Strict Separation of Revenue Bases**: Booked pipeline, service-completion (accrual) revenue, cash collections, refunds, prepaid wallet redemptions, and uncollected balances (`balance_due`) are **never** blended into a single ambiguous "Revenue" number.
3. **Branch & Tenant Isolation**:
   - All queries enforce `organization_id = current_user.organization_id`.
   - Owners and org-wide managers (`branch_id IS NULL` role assignment) may query a single branch or aggregate across all active branches in the organization.
   - Branch-scoped managers/staff may only query branches assigned in their `user_branch_roles`; requesting an unauthorized branch or an org-wide roll-up returns `403 PERMISSION_DENIED`.

---

## 2. Date, Timezone & Branch Boundaries

- **Input Window**: `from_date` and `to_date` (inclusive calendar dates, e.g., `2026-11-01` to `2026-11-30`). Default window when omitted is the trailing 30 days ending today in the resolved timezone (`max_span <= 366` days).
- **Timezone Resolution**:
  - When `branch_id` is specified: uses `branches.timezone` (e.g., `Asia/Kolkata`).
  - When viewing All Authorized Branches (`branch_id = NULL`): uses `organizations.timezone` (fallback `Asia/Kolkata`, then `UTC`).
- **UTC Boundary Conversion**:
  - Local `[from_date 00:00:00, (to_date + 1 day) 00:00:00)` is converted to half-open UTC timestamps `[start_utc, end_utc)`.
  - Predicates use `timestamp >= start_utc AND timestamp < end_utc` so PostgreSQL B-tree indexes on `appointments.start_at`, `payments.paid_at`/`created_at`, `refunds.processed_at`/`created_at`, and `cancellation_records.created_at` remain index-scannable.
- **Prior Period Comparison**:
  - For a span of `N = (to_date - from_date).days + 1` days, the comparison window is the immediately preceding `N` local days `[from_date - N days, from_date - 1 day]`.
- **Daily Trend Bucketing**:
  - Timestamp columns are projected into local calendar dates via `DATE(timezone(tz_name, col))` inside the `[start_utc, end_utc)` window.

### Which Timestamp Governs Each Domain?

| Domain | Timestamp Column | Rationale |
|---|---|---|
| Appointments, Booked & Recognized Revenue, Service Mix | `appointments.start_at` | Reflects the service appointment schedule date rather than admin edit time. |
| Cash Collections (`payments`) | `COALESCE(payments.paid_at, payments.created_at)` | Matches actual verified settlement/capture time (gateway webhook or counter checkout). |
| Refunds (`refunds`) | `COALESCE(refunds.processed_at, refunds.created_at)` | Matches when the refund was executed/confirmed. |
| Cancellations & Policy Outcomes | `cancellation_records.created_at` (for policy ledger) / `appointments.start_at` (for scheduled-slot cancel rate) | Policy outcomes occur at cancellation time; slot loss rate aligns to scheduled appointments in the window. |
| Wallet Liability (Balance) | Point-in-time snapshot (`NOW()`) | Liability is a balance-sheet figure (`SUM(wallets.cached_balance)`), not a flow. |
| Wallet Inflows / Outflows | `wallet_transactions.created_at` | Tracks credits, booking debits, and expiries executed during the window. |
| Customer Profile Acquisition | `customers.created_at` vs `appointments.start_at` | Separates new profile signups from new vs returning appointment visits. |

---

## 3. Financial & Revenue Definitions (Anti-Misleading Design)

### 3.1 Revenue & Receivables (Service / Accrual View)

- **Active Booked Revenue (Scheduled Pipeline)**:
  $$\sum \text{appointments.grand\_total} \quad \text{where } \text{status} \in \{\text{pending\_payment}, \text{confirmed}, \text{checked\_in}, \text{in\_service}, \text{completed}\}$$
- **Cancelled / No-Show Lost Booking Value**:
  $$\sum \text{appointments.grand\_total} \quad \text{where } \text{status} \in \{\text{cancelled}, \text{no\_show}\}$$
- **Expired Hold Value** *(reported separately, excluded from Booked Revenue)*:
  $$\sum \text{appointments.grand\_total} \quad \text{where } \text{status} = \text{expired}$$
  Unpaid online payment-link holds that timed out before confirmation never inflate booked revenue.
- **Completed / Recognized Revenue (Gross Total)**:
  $$\sum \text{appointments.grand\_total} \quad \text{where } \text{status} = \text{completed}$$
  Accompanied by:
  - `recognized_subtotal = SUM(subtotal)` (catalog price before discounts/surge/tax)
  - `recognized_discount_total = SUM(discount_total)`
  - `recognized_surge_total = SUM(surge_total)`
  - `recognized_tax_total = SUM(tax_total)`
  - `recognized_net_of_tax = recognized_revenue - recognized_tax_total`
- **Average Completed Ticket**:
  $$\frac{\text{recognized\_revenue}}{\text{completed\_appointments\_count}} \quad (0.00 \text{ if count} = 0)$$
- **Recognized Unpaid Receivables (Completed AR)**:
  $$\sum \text{appointments.balance\_due} \quad \text{where } \text{status} = \text{completed} \land \text{balance\_due} > 0$$
  Represents completed services that still have an unpaid balance (`completed` AR).
- **Upcoming / In-Progress Balance Due**:
  $$\sum \text{appointments.balance\_due} \quad \text{where } \text{status} \in \{\text{pending\_payment}, \text{confirmed}, \text{checked\_in}, \text{in\_service}\} \land \text{balance\_due} > 0$$
  Expected future counter collection upon service completion; separated from Completed AR so unpaid bills and scheduled balances are not mixed.

### 3.2 Cash Collections, Refunds & Wallet Settlement (Cash-Basis View)

- **Gross Collected Payments**:
  $$\sum \text{payments.amount} \quad \text{where } \text{payments.status} \in \{\text{paid}, \text{partially\_refunded}, \text{refunded}\}$$
  Includes verified gateway captures and recorded counter payments (`cash`, `upi`, `card`, `netbanking`, `pos`), segmented by `purpose` (`advance`, `balance`, `package`, `membership`) and tender `method`. Unverified `created`/`pending`/`failed`/`expired` attempts are **never** included.
- **Refunds Processed**:
  $$\sum \text{refunds.amount} \quad \text{where } \text{refunds.status} \in \{\text{processed}, \text{manual}\}$$
- **Net Cash Collections**:
  $$\text{net\_cash\_collections} = \text{gross\_collected\_payments} - \text{refunds\_processed}$$
- **Prepaid Wallet Applied**:
  $$\sum \text{appointments.wallet\_applied} \quad \text{where } \text{status} = \text{completed}$$
  Wallet redemptions settle service value using previously held customer credit liability and are displayed separately from new cash collections to prevent double-counting.

---

## 4. Appointments & Booking Statuses

- **Total Valid Bookings (Excluding Expired Holds)**: Count of `appointments` in `[start_utc, end_utc)` with `status != 'expired'`.
- **Status Counts**: Exact counts for each status: `pending_payment`, `confirmed`, `checked_in`, `in_service`, `completed`, `cancelled`, `no_show`, `expired`.
- **Completion Rate (%)**:
  $$\frac{\text{completed\_count}}{\text{total\_valid\_bookings}} \times 100$$
- **Source Breakdown**: Grouped by `appointments.source` (`dashboard`, `online`, `whatsapp`, `walk_in`, `ai_receptionist`, etc.) showing count, completed count, and recognized revenue.

---

## 5. Deposits & Cancellations

- **Advance Deposits Collected**: `SUM(payments.amount)` where `purpose = 'advance'` and `status IN ('paid', 'partially_refunded', 'refunded')`.
- **Pending Deposits**: Count and `SUM(payments.amount)` where `payments.status IN ('created', 'pending')` and `purpose = 'advance'` (and active appointments in `pending_payment`).
- **Cancellation & No-Show Rates**:
  - `cancellation_rate_pct = (cancelled_count / total_valid_bookings) * 100`
  - `noshow_rate_pct = (no_show_count / total_valid_bookings) * 100`
- **Cancellation Policy Resolution (`cancellation_records`)**:
  - Aggregates `advance_paid_amount`, `forfeited_amount`, `credited_amount` (carried forward to wallet), and `refunded_amount` (returned to payment source), plus `force_majeure_override` count, grouped by `outcome` and `initiated_by`.

---

## 6. Customer Wallet Liability

- **Organization Scope Note**: Wallets (`wallets`) are organization-scoped (`uq_wallets_org_customer`) rather than branch-bound. Balance-sheet liability is therefore always reported at the **organization** level (`organization_id`), while `wallet_transactions` activity can optionally filter by `WalletTransaction.branch_id` when specified.
- **Total Outstanding Wallet Liability**: `SUM(wallets.cached_balance)` across active non-deleted customers in the organization.
- **Open Lot Audit Check**: Cross-checked against `SUM(wallet_transactions.remaining_amount)` where `remaining_amount > 0` and `(expires_at IS NULL OR expires_at > NOW())` to surface any ledger/cache discrepancy.
- **Expiring Liability (14d / 30d)**: `SUM(remaining_amount)` for open non-expired lots whose `expires_at` falls within the next 14 or 30 days.
- **Period Wallet Flows**:
  - `credits_issued`: `SUM(amount)` for `tx_type IN ('credit_advance_carry', 'credit_refund', 'credit_goodwill', 'credit_referral', 'extension')` and `amount > 0`.
  - `redeemed_amount`: `SUM(ABS(amount))` for `tx_type = 'debit_booking'`.
  - `expired_amount`: `SUM(ABS(amount))` for `tx_type = 'debit_expiry'`.
  - `manual_adjustments_net`: `SUM(amount)` for `tx_type IN ('debit_manual', 'reversal')`.

---

## 7. Staff Performance, Service Analytics & Customer Trends

### 7.1 Staff Performance (`/reports/staff-performance` via `CommissionService`)
- **Recognized Revenue Attributed**: `SUM(appointment_services.price)` for `appointment.status = 'completed'`.
- **Utilisation (%)**:
  $$\frac{\text{booked\_service\_minutes}}{\text{scheduled\_shift\_minutes}} \times 100$$
  where `scheduled_shift_minutes` sums active weekly `staff_schedules` (`kind = 'shift'`) within `[from_date, to_date]` minus approved `staff_leaves` overlapping shifts (capped at `100%` display or raw ratio).
- **Repeat Rate (%)**: Percentage of unique completed customers served by the staff member in the period who had `>= 2` completed visits overall or had a prior completed visit before the window.

### 7.2 Service & Category Analytics (`/reports/services`)
- **Service Line Volume & Revenue**: Aggregated over `appointment_services JOIN appointments JOIN services LEFT JOIN service_categories`.
- **Recognized Service Revenue**: `SUM(appointment_services.price)` where `appointments.status = 'completed'`.
- **Revenue Share (%)**: `(service_recognized_revenue / total_service_recognized_revenue) * 100`.
- **Note**: Line-item service revenue reflects catalog/line prices (`appointment_services.price`) before appointment-level bundle discounts/tax; appointment-level `recognized_revenue` reflects final `grand_total`.

### 7.3 Customer Trends (`/reports/customers`)
- **Unique Visiting Customers**: Count of distinct `appointments.customer_id` in `[start_utc, end_utc)` with `status NOT IN ('expired', 'cancelled')` (separately tracking completed visitors).
- **New vs Returning Visitors**:
  - A visiting customer is **New in Period** if they have zero prior non-cancelled/non-expired appointments (`appointments.start_at < start_utc` and `status IN ('confirmed', 'checked_in', 'in_service', 'completed')`). Otherwise **Returning**.
- **Consent & Opt-in Rates**: Percentage of active organization customers with `whatsapp_opt_in = TRUE` and `marketing_opt_in = TRUE AND marketing_opt_out_at IS NULL`.

---

## 8. Permissions & Audit Trail

| Permission Code | Endpoints Covered | Default Roles |
|---|---|---|
| `reports.view` | `/reports/overview`, `/reports/cancellations`, `/reports/services`, `/reports/customers` | `owner`, `branch_manager` |
| `reports.finance` | `/reports/finance`, `/reports/wallet-liability`, `/reports/export` | `owner`, `branch_manager` |
| `reports.staff` / `commissions.view` | `/reports/staff-performance` | `owner`, `branch_manager`, `stylist` (self-only) |

- Every CSV export (`GET /reports/export`) writes an immutable `audit_logs` record (`action = 'report.exported'`) capturing actor, branch scope, date range, and report type, and escapes leading formula characters (`=`, `+`, `-`, `@`, `\t`, `\r`) to neutralize spreadsheet CSV injection.
