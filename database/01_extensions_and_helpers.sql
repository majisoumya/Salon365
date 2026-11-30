-- ============================================================================
-- Salon360 - Supabase Script 01: Extensions and Helper Functions
-- Copy and paste this directly into your Supabase Dashboard SQL Editor and click "Run".
-- ============================================================================

-- 1. Enable Required PostgreSQL Extensions
-- btree_gist: Enables GiST indexing for scalar types, required for double-booking exclusion constraints.
CREATE EXTENSION IF NOT EXISTS btree_gist;

-- pgcrypto: Provides cryptographic functions and gen_random_uuid() for primary keys.
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- pg_trgm: Trigram matching for fast fuzzy customer name/phone searching.
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- 2. Generic Function to Automatically Update 'updated_at' Timestamps
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- 3. Security Function to Enforce Append-Only Tables (Blocks UPDATE and DELETE)
CREATE OR REPLACE FUNCTION prevent_audit_log_modification()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'This table is strictly append-only. Modification or deletion of records is forbidden.';
END;
$$ LANGUAGE plpgsql;
