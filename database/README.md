# Salon360 — Supabase PostgreSQL Database Instructions

This directory contains production-ready PostgreSQL SQL scripts tailored specifically for your **Supabase** project.

---

## 1. Quick Setup via Supabase SQL Editor

To set up the foundational database schema in Supabase, navigate to your **Supabase Dashboard** -> **SQL Editor** -> **New Query**, and execute the scripts in the following order:

| Step | Script File | Purpose |
|---|---|---|
| **Step 1** | [`01_extensions_and_helpers.sql`](file:///d:/my%20computer/destop(backup)/fiveer/salon360/database/01_extensions_and_helpers.sql) | Enables `btree_gist`, `pgcrypto`, `pg_trgm` extensions, and creates timestamp/audit triggers. |
| **Step 2** | [`02_tenancy_and_identity.sql`](file:///d:/my%20computer/destop(backup)/fiveer/salon360/database/02_tenancy_and_identity.sql) | Creates foundational tables: `organizations`, `branches`, `users`, `roles`, `permissions`, `role_permissions`, `user_branch_roles`, `refresh_tokens`, `business_settings`, `audit_logs`, and `idempotency_keys`. |
| **Step 3** | [`03_seed_foundational_data.sql`](file:///d:/my%20computer/destop(backup)/fiveer/salon360/database/03_seed_foundational_data.sql) | Seeds system roles (`owner`, `branch_manager`, `receptionist`, `stylist`), complete permission codes, role mappings, and default settings. |
| *(Reset only)* | [`04_rollback_foundational.sql`](file:///d:/my%20computer/destop(backup)/fiveer/salon360/database/04_rollback_foundational.sql) | Cleanly drops foundational tables in reverse dependency order if you need to reset. |

---

## 2. Connecting the FastAPI Backend to Supabase

In your local `.env` file, update `DATABASE_URL` with your Supabase PostgreSQL credentials.

### Recommended: Transaction Pooler (Port 6543)
If running inside containers or serverless environments, use Supabase's transaction pooler:
```env
DATABASE_URL=postgresql+asyncpg://postgres.[YOUR-PROJECT-REF]:[YOUR-PASSWORD]@aws-0-[YOUR-REGION].pooler.supabase.com:6543/postgres
```

### Alternative: Direct Connection (Port 5432)
```env
DATABASE_URL=postgresql+asyncpg://postgres:[YOUR-PASSWORD]@db.[YOUR-PROJECT-REF].supabase.co:5432/postgres
```

> **Note:** The backend engine in `backend/app/db/session.py` automatically detects port `6543` and configures `prepared_statement_cache_size = 0` to ensure optimal performance with Supabase's Supavisor connection pooler.

---

## 3. Database Architecture & Guarantees

1. **Multi-Tenancy & Branch Scoping**:
   - `organizations` is the tenant root.
   - Every branch-specific entity holds an indexed `organization_id` and `branch_id`.
   - `user_branch_roles` maps roles to users per branch (with `branch_id IS NULL` representing organization-wide privileges).

2. **Tamper-Proof Audit Logging**:
   - The `audit_logs` table has a database trigger `trg_audit_logs_append_only` that strictly throws an exception on any `UPDATE` or `DELETE` attempt.

3. **Double-Booking Prevention Prerequisite**:
   - The `btree_gist` extension enabled in Step 1 is the essential foundation for the upcoming GiST exclusion constraint on `appointment_services` (`staff_id WITH =, occupied WITH &&`).
