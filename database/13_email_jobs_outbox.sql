-- Non-destructive migration: Durable Email Outbox (`email_jobs`)
CREATE TABLE IF NOT EXISTS email_jobs (
    id UUID PRIMARY KEY,
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    branch_id UUID NULL REFERENCES branches(id) ON DELETE SET NULL,
    appointment_id UUID NULL REFERENCES appointments(id) ON DELETE SET NULL,
    customer_id UUID NULL REFERENCES customers(id) ON DELETE SET NULL,
    recipient_email VARCHAR(255) NOT NULL,
    template_type VARCHAR(64) NOT NULL DEFAULT 'booking_confirmation',
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(20) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'processing', 'sent', 'failed')),
    attempt_count INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 5,
    next_retry_at TIMESTAMPTZ NULL,
    last_attempted_at TIMESTAMPTZ NULL,
    sent_at TIMESTAMPTZ NULL,
    last_error TEXT NULL,
    idempotency_key VARCHAR(160) NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_email_jobs_org ON email_jobs (organization_id);
CREATE INDEX IF NOT EXISTS idx_email_jobs_appt ON email_jobs (appointment_id);
CREATE INDEX IF NOT EXISTS idx_email_jobs_due ON email_jobs (status, next_retry_at, created_at);
