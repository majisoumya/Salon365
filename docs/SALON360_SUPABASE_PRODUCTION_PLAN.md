# Salon360 — Supabase Production Plan (Vercel)

## 1. Keep Existing Supabase Database
- Do **not** create a new database, reset tables, or drop schemas. All six Vercel projects connect to the existing Supabase PostgreSQL database through `salon360-api`.

## 2. Connection URL & Pooler Strategy
- **Runtime (`DATABASE_URL` in Vercel `salon360-api`):**
  Use Supabase's **Transaction Pooler** endpoint (port `6543`, host `*.pooler.supabase.com`) with `postgresql+asyncpg://...`.
  - `backend/app/db/session.py` automatically disables `asyncpg` statement caches (`statement_cache_size=0`, `prepared_statement_cache_size=0`) when `:6543` or `pooler.supabase.com` is detected.
  - When `VERCEL` is set, `session.py` uses `NullPool` so Vercel instances do not hold idle connections against Supabase's pooler limit.
- **Migrations (`alembic` / SQL):**
  Run schema migrations from a controlled admin/CI environment using Supabase's **Direct Connection** or **Session Pooler** (port `5432`), never during serverless HTTP cold starts.

## 3. Transaction Safety & Idempotency
- Booking slot creation, wallet debits/credits, and payment confirmations use explicit PostgreSQL transactions (`SELECT ... FOR UPDATE` row locks on `appointments`, `wallets`, `wallet_transactions`, `inventory_products`) and idempotency keys (`idempotency_key` on `wallet_transactions` and payment webhook events).
- Double-booking prevention relies on PostgreSQL constraints and transactional locking in `BookingService` and `PublicBookingService`.

## 4. Production Migration Checklist (Before Deploying)
1. Verify all 12 SQL files in `database/` (`01` through `12`) are applied in Supabase.
2. Verify `DATABASE_SSL_MODE=require` and `DATABASE_URL` uses port `6543` in Vercel `salon360-api`.
3. Take a Supabase point-in-time / manual backup before any future schema migration.
