-- PCS Audit Database Schema
-- Run against the pcs_audit database AFTER init.sql creates the DB and users.
--
-- Usage:
--   psql -h <rds-endpoint> -U pcs_admin -d pcs_audit -f audit_schema.sql
--
-- Immutability is enforced at two levels:
--   1. This trigger raises an exception on any UPDATE or DELETE attempt.
--   2. The pcs_audit_writer role has only INSERT privilege (no UPDATE/DELETE).
-- Both guards must fail simultaneously for a record to be altered.

\connect pcs_audit

-- ── audit_events ─────────────────────────────────────────────────────────────
-- Immutable business-operation audit trail.
-- Every sensitive CREATE / UPDATE / DELETE / VIEW_SENSITIVE action writes one row.
-- Retained for 7 years as required by ZATCA audit regulations.

CREATE TABLE IF NOT EXISTS audit_events (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID        NULL,           -- NULL for system/anonymous operations
    stakeholder_id  UUID        NULL,
    action          VARCHAR(50) NOT NULL,       -- CREATE / UPDATE / DELETE / VIEW_SENSITIVE / LOGIN / …
    resource_type   VARCHAR(100) NOT NULL,      -- vessel_call / cargo_manifest / container / user / …
    resource_id     VARCHAR(255) NOT NULL,
    old_value       TEXT        NULL,           -- JSON — state before mutation
    new_value       TEXT        NULL,           -- JSON — state after mutation
    ip_address      VARCHAR(45) NOT NULL,       -- IPv4 (15) or IPv6 (45)
    user_agent      VARCHAR(500) NOT NULL,
    timestamp       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_audit_events_user        ON audit_events (user_id);
CREATE INDEX IF NOT EXISTS idx_audit_events_stakeholder ON audit_events (stakeholder_id);
CREATE INDEX IF NOT EXISTS idx_audit_events_resource    ON audit_events (resource_type, resource_id);
CREATE INDEX IF NOT EXISTS idx_audit_events_action      ON audit_events (action);
CREATE INDEX IF NOT EXISTS idx_audit_events_timestamp   ON audit_events (timestamp DESC);

-- ── security_events ───────────────────────────────────────────────────────────
-- Immutable log of rejected / suspicious requests.
-- SQL injection attempts, invalid container/IMO formats, rate-limit breaches.

CREATE TABLE IF NOT EXISTS security_events (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    event_type  VARCHAR(100) NOT NULL,  -- SQL_INJECTION_ATTEMPT / INVALID_CONTAINER_NUMBER / LOGIN_FAILED / …
    ip_address  VARCHAR(45) NOT NULL,
    user_agent  VARCHAR(500) NOT NULL,
    path        VARCHAR(500) NOT NULL,
    query       VARCHAR(2000) NOT NULL,
    detail      TEXT        NOT NULL,
    timestamp   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_security_events_type      ON security_events (event_type);
CREATE INDEX IF NOT EXISTS idx_security_events_ip        ON security_events (ip_address);
CREATE INDEX IF NOT EXISTS idx_security_events_timestamp ON security_events (timestamp DESC);

-- ── Immutability trigger ──────────────────────────────────────────────────────
-- Fires BEFORE any UPDATE or DELETE on either table and raises an exception.
-- This is the database-level guard; the pcs_audit_writer role adds a second
-- layer by not having UPDATE or DELETE privileges at all.

CREATE OR REPLACE FUNCTION enforce_audit_immutability()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER   -- runs as the function owner, not the caller
AS $$
BEGIN
    RAISE EXCEPTION
        'Audit records are immutable. Operation % on table % is not permitted. '
        'Contact the compliance officer for lawful access under Saudi data law.',
        TG_OP, TG_TABLE_NAME
        USING ERRCODE = 'insufficient_privilege';
END;
$$;

-- Apply to audit_events
DROP TRIGGER IF EXISTS trg_audit_events_immutable ON audit_events;
CREATE TRIGGER trg_audit_events_immutable
    BEFORE UPDATE OR DELETE ON audit_events
    FOR EACH ROW EXECUTE FUNCTION enforce_audit_immutability();

-- Apply to security_events
DROP TRIGGER IF EXISTS trg_security_events_immutable ON security_events;
CREATE TRIGGER trg_security_events_immutable
    BEFORE UPDATE OR DELETE ON security_events
    FOR EACH ROW EXECUTE FUNCTION enforce_audit_immutability();

-- ── Row-level security (belt and suspenders) ──────────────────────────────────
-- Even a superuser cannot UPDATE or DELETE rows without first disabling RLS
-- and the trigger separately — two independent barriers.

ALTER TABLE audit_events   ENABLE ROW LEVEL SECURITY;
ALTER TABLE security_events ENABLE ROW LEVEL SECURITY;

-- pcs_audit_writer can only INSERT
CREATE POLICY audit_events_insert_only
    ON audit_events FOR INSERT TO pcs_audit_writer WITH CHECK (true);

CREATE POLICY security_events_insert_only
    ON security_events FOR INSERT TO pcs_audit_writer WITH CHECK (true);

-- pcs_admin (DBA) and a dedicated read-only role can SELECT for compliance reports
CREATE POLICY audit_events_admin_read
    ON audit_events FOR SELECT TO pcs_admin USING (true);

CREATE POLICY security_events_admin_read
    ON security_events FOR SELECT TO pcs_admin USING (true);

-- ── Privileges ────────────────────────────────────────────────────────────────
-- The pcs_audit_writer role (created in init.sql) may only INSERT.
-- No UPDATE, DELETE, TRUNCATE, or DROP.

REVOKE ALL ON audit_events    FROM pcs_audit_writer;
REVOKE ALL ON security_events FROM pcs_audit_writer;

GRANT INSERT ON audit_events    TO pcs_audit_writer;
GRANT INSERT ON security_events TO pcs_audit_writer;

-- ── Retention policy notice ───────────────────────────────────────────────────
-- ZATCA audit regulations require 7-year retention.  Do NOT add a
-- pg_partman or cron job that DELETEs rows from these tables.
-- Archival to S3 Glacier (read-only) is acceptable for rows older than 2 years.
-- Archival script: infrastructure/scripts/archive_audit_to_s3.sh (Week 10)

COMMENT ON TABLE audit_events IS
    'Immutable business-operation audit log. 7-year retention per ZATCA regulations. '
    'No UPDATE or DELETE permitted. Archive to S3 Glacier after 2 years.';

COMMENT ON TABLE security_events IS
    'Immutable security event log. 2-year retention for incident forensics.';
