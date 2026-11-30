-- ============================================================================
-- SALON360 DATABASE MIGRATION 11: APPOINTMENTS, SERVICE LINES & SCHEDULING
-- ============================================================================
-- Architecture: Section 13 (Appointment & Availability Architecture)
-- Provides:
--   1. btree_gist extension for PostgreSQL GiST range exclusion constraints.
--   2. appointments: Visit records, status state machine, pricing/cancellation snapshots.
--   3. appointment_services: Service lines with buffer ranges and GiST exclusion constraint
--      guaranteeing NO DOUBLE BOOKINGS at the database engine level.
--   4. appointment_status_history: Append-only audit log of status transitions.
--   5. Automatic trigger for computing occupied range including before/after buffers.
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS btree_gist;

-- 1. APPOINTMENTS TABLE
CREATE TABLE IF NOT EXISTS appointments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    branch_id UUID NOT NULL REFERENCES branches(id) ON DELETE RESTRICT,
    customer_id UUID NOT NULL REFERENCES customers(id) ON DELETE RESTRICT,
    
    -- Status state machine
    status VARCHAR(50) NOT NULL DEFAULT 'confirmed'
        CHECK (status IN ('pending_payment', 'confirmed', 'checked_in', 'in_service', 'completed', 'cancelled', 'no_show', 'expired')),
    
    -- Acquisition source
    source VARCHAR(50) NOT NULL DEFAULT 'dashboard'
        CHECK (source IN ('web', 'whatsapp', 'dashboard', 'walk_in')),
    
    -- Appointment times (stored in UTC)
    start_at TIMESTAMPTZ NOT NULL,
    end_at TIMESTAMPTZ NOT NULL,
    
    -- Financial breakdown
    subtotal NUMERIC(10,2) NOT NULL DEFAULT 0.00 CHECK (subtotal >= 0),
    discount_total NUMERIC(10,2) NOT NULL DEFAULT 0.00 CHECK (discount_total >= 0),
    surge_total NUMERIC(10,2) NOT NULL DEFAULT 0.00 CHECK (surge_total >= 0),
    tax_total NUMERIC(10,2) NOT NULL DEFAULT 0.00 CHECK (tax_total >= 0),
    grand_total NUMERIC(10,2) NOT NULL DEFAULT 0.00 CHECK (grand_total >= 0),
    advance_required NUMERIC(10,2) NOT NULL DEFAULT 0.00 CHECK (advance_required >= 0),
    advance_paid NUMERIC(10,2) NOT NULL DEFAULT 0.00 CHECK (advance_paid >= 0),
    wallet_applied NUMERIC(10,2) NOT NULL DEFAULT 0.00 CHECK (wallet_applied >= 0),
    balance_due NUMERIC(10,2) NOT NULL DEFAULT 0.00 CHECK (balance_due >= 0),
    
    -- Immutable policy & pricing snapshots
    pricing_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    cancellation_policy_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    
    notes TEXT,
    idempotency_key VARCHAR(100),
    
    -- Cancellation audit
    cancelled_at TIMESTAMPTZ,
    cancelled_by UUID REFERENCES users(id) ON DELETE SET NULL,
    cancel_reason TEXT,
    
    -- Completion timestamp
    completed_at TIMESTAMPTZ,
    
    -- Optimistic locking version
    version INTEGER NOT NULL DEFAULT 1,
    
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. APPOINTMENT SERVICES TABLE (SERVICE LINES & GIST NO-OVERLAP CONSTRAINT)
CREATE TABLE IF NOT EXISTS appointment_services (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    appointment_id UUID REFERENCES appointments(id) ON DELETE CASCADE,
    branch_service_id UUID NOT NULL REFERENCES branch_services(id) ON DELETE RESTRICT,
    service_id UUID NOT NULL REFERENCES services(id) ON DELETE RESTRICT,
    staff_id UUID NOT NULL REFERENCES staff(id) ON DELETE RESTRICT,
    
    starts_at TIMESTAMPTZ NOT NULL,
    ends_at TIMESTAMPTZ NOT NULL,
    buffer_before_min INTEGER NOT NULL DEFAULT 0 CHECK (buffer_before_min >= 0),
    buffer_after_min INTEGER NOT NULL DEFAULT 0 CHECK (buffer_after_min >= 0),
    
    -- Occupied range: [starts_at - buffer_before, ends_at + buffer_after)
    occupied TSTZRANGE NOT NULL,
    
    price NUMERIC(10,2) NOT NULL DEFAULT 0.00 CHECK (price >= 0),
    duration_min INTEGER NOT NULL CHECK (duration_min > 0),
    
    status VARCHAR(50) NOT NULL DEFAULT 'booked'
        CHECK (status IN ('held', 'booked', 'in_service', 'completed', 'cancelled')),
    
    -- TTL for held slots (automatic cleanup)
    expires_at TIMESTAMPTZ,
    
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- GIST EXCLUSION CONSTRAINT: Zero double-booking guarantee at DB engine level!
    CONSTRAINT no_staff_overlap EXCLUDE USING gist (
        staff_id WITH =,
        occupied WITH &&
    ) WHERE (status IN ('held', 'booked', 'in_service'))
);

-- 3. TRIGGER TO AUTOMATICALLY COMPUTE OCCUPIED RANGE ON INSERT / UPDATE
CREATE OR REPLACE FUNCTION fn_compute_appointment_service_occupied()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.buffer_before_min IS NULL THEN
        NEW.buffer_before_min := 0;
    END IF;
    IF NEW.buffer_after_min IS NULL THEN
        NEW.buffer_after_min := 0;
    END IF;
    
    -- Compute timestamp range including buffers
    NEW.occupied := tstzrange(
        NEW.starts_at - (NEW.buffer_before_min || ' minutes')::interval,
        NEW.ends_at + (NEW.buffer_after_min || ' minutes')::interval,
        '[)'
    );
    NEW.updated_at := NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_appointment_services_occupied ON appointment_services;

CREATE TRIGGER trg_appointment_services_occupied
BEFORE INSERT OR UPDATE OF starts_at, ends_at, buffer_before_min, buffer_after_min
ON appointment_services
FOR EACH ROW
EXECUTE FUNCTION fn_compute_appointment_service_occupied();

-- 4. APPOINTMENT STATUS HISTORY TABLE (AUDIT TRAIL)
CREATE TABLE IF NOT EXISTS appointment_status_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    appointment_id UUID NOT NULL REFERENCES appointments(id) ON DELETE CASCADE,
    from_status VARCHAR(50),
    to_status VARCHAR(50) NOT NULL,
    changed_by_type VARCHAR(50) NOT NULL CHECK (changed_by_type IN ('customer', 'user', 'system', 'ai')),
    changed_by_id UUID,
    reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. INDEXES FOR PERFORMANCE
CREATE INDEX IF NOT EXISTS idx_appointments_branch_start ON appointments (branch_id, start_at);
CREATE INDEX IF NOT EXISTS idx_appointments_customer_start ON appointments (customer_id, start_at DESC);
CREATE INDEX IF NOT EXISTS idx_appointments_branch_status ON appointments (branch_id, status, start_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_appointments_idempotency ON appointments (organization_id, idempotency_key) WHERE idempotency_key IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_appointment_services_staff_start ON appointment_services (staff_id, starts_at);
CREATE INDEX IF NOT EXISTS idx_appointment_services_appointment_id ON appointment_services (appointment_id);
CREATE INDEX IF NOT EXISTS idx_appointment_services_occupied_gist ON appointment_services USING gist (occupied);
CREATE INDEX IF NOT EXISTS idx_appointment_services_held_expiry ON appointment_services (expires_at) WHERE status = 'held';

CREATE INDEX IF NOT EXISTS idx_appointment_status_history_appointment ON appointment_status_history (appointment_id, created_at ASC);
