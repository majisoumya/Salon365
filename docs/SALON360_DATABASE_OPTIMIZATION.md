# Salon360 — Supabase Database Optimization Audit

## Existing Index Coverage (Verified via `pg_indexes`)
Supabase already has `378` indexes across `public`, including composite indexes on all hot tables:
- `appointments`: `idx_appointments_branch_start`, `idx_appointments_branch_status`, `idx_appointments_customer_start`, `idx_appointments_org_start_status`, `idx_appointments_org_completed_ar`
- `appointment_services`: `idx_appointment_services_appointment_id`, `idx_appointment_services_staff_start`, `idx_appointment_services_occupied_gist`
- `payments`: `idx_payments_org_branch_capture`, `idx_payments_appt_status`, `idx_payments_created_at` (plus redundant `ix_payments_created_at`)
- `customers`: `idx_customers_org_name`, `idx_customers_org_email`, `idx_customers_last_visit`, `uq_customers_org_phone`
- `staff`: `idx_staff_branch_active_bookable`
- `branch_services`: `idx_branch_services_branch_active`

## Serverless Connection Pooling (`backend/app/db/session.py`)
- Uses `NullPool` when `VERCEL` is set, with `statement_cache_size=0`, `prepared_statement_cache_size=0`, and unique UUID prepared statement names for Supavisor port `6543` transaction pooling.

## Findings & Migration Policy
- No new indexes are required right now (existing composite indexes already cover branch/date/status/customer/staff filters).
- Primary DB latency bottleneck is remote WAN round-trip time (~485–510 ms/query), which is addressed by Upstash Redis L2 caching rather than adding redundant indexes.
- No destructive migrations were run; no tables were dropped or altered.
