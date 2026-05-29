-- =============================================================================
-- PCS Port Community System — PostgreSQL Initialization Script
-- Run once after RDS provisioning as the master user (pcs_admin)
--
-- HOW TO RUN:
--   1. Retrieve credentials from Secrets Manager:
--        aws secretsmanager get-secret-value \
--          --secret-id <secret_arn from terraform output secret_arn> \
--          --region me-south-1 \
--          --query SecretString --output text
--
--   2. Run this script against the pcs_core database:
--        psql "host=<rds_endpoint> port=5432 dbname=pcs_core \
--              user=pcs_admin password=<retrieved_password> sslmode=require" \
--          -f init.sql
--
--   Note: pcs_core is created by Terraform (db_name parameter).
--         This script creates pcs_audit and all application users.
-- =============================================================================

-- =============================================================================
-- SECTION 1: Create the pcs_audit database
-- Cannot run CREATE DATABASE inside a transaction block — must be run
-- with autocommit. psql executes top-level statements outside transactions.
-- =============================================================================

CREATE DATABASE pcs_audit
    ENCODING    'UTF8'
    LC_COLLATE  'en_US.UTF-8'
    LC_CTYPE    'en_US.UTF-8'
    TEMPLATE    template0
    CONNECTION LIMIT 50;  -- Reserve headroom; audit writes are low-frequency

COMMENT ON DATABASE pcs_core IS
    'PCS transactional database. Stores vessel calls, cargo manifests, '
    'container events, berth schedules, customs declarations, and stakeholder accounts. '
    'Owned by Port Authority IT. Data residency: AWS me-south-1 (Bahrain). '
    'Compliance: Saudi PDPL, NCA ECC-1, MAWANI port regulations.';

COMMENT ON DATABASE pcs_audit IS
    'PCS immutable audit log database. Append-only record of all state changes '
    'across the Port Community System. No UPDATE or DELETE permitted for application users. '
    'Retention: 7 years per Saudi customs and port authority regulations.';

-- =============================================================================
-- SECTION 2: Application users
-- pcs_admin    — master user (created by RDS, used only for DBA operations)
-- pcs_app      — FastAPI backend service account (CRUD on pcs_core)
-- pcs_audit_writer — audit service account (INSERT-only on pcs_audit)
-- =============================================================================

-- pcs_app: The FastAPI application service account.
-- Password stored in Secrets Manager — never hardcoded.
-- Replace <PCS_APP_PASSWORD> with the value you generate and store in Secrets Manager.
CREATE USER pcs_app WITH
    PASSWORD    '<PCS_APP_PASSWORD>'
    LOGIN
    NOSUPERUSER
    NOCREATEDB
    NOCREATEROLE
    CONNECTION LIMIT 450;  -- Reserve 50 connections for pcs_admin DBA access

COMMENT ON ROLE pcs_app IS
    'PCS FastAPI application service account. '
    'Full CRUD on pcs_core. Read-only on pcs_audit. No DDL privileges.';

-- pcs_audit_writer: Used by the audit middleware to write immutable event records.
-- Separate credential so a compromised app credential cannot tamper with audit data.
CREATE USER pcs_audit_writer WITH
    PASSWORD    '<PCS_AUDIT_PASSWORD>'
    LOGIN
    NOSUPERUSER
    NOCREATEDB
    NOCREATEROLE
    CONNECTION LIMIT 20;

COMMENT ON ROLE pcs_audit_writer IS
    'PCS audit service account. INSERT-only on pcs_audit.audit_events table. '
    'Cannot SELECT, UPDATE, or DELETE audit records. '
    'Enforces immutability of the audit trail at the database level.';

-- =============================================================================
-- SECTION 3: Permissions on pcs_core
-- =============================================================================

\connect pcs_core

-- Schema ownership
GRANT CONNECT ON DATABASE pcs_core TO pcs_app;
GRANT USAGE ON SCHEMA public TO pcs_app;

-- Table privileges — pcs_app can read and write operational data
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO pcs_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO pcs_app;

-- Ensure future tables created by pcs_admin are also accessible to pcs_app
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO pcs_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO pcs_app;

-- pcs_audit_writer has read-only access to pcs_core
-- (needed to look up vessel IDs and cargo references before writing audit records)
GRANT CONNECT ON DATABASE pcs_core TO pcs_audit_writer;
GRANT USAGE ON SCHEMA public TO pcs_audit_writer;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO pcs_audit_writer;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT ON TABLES TO pcs_audit_writer;

-- =============================================================================
-- SECTION 4: Permissions on pcs_audit
-- =============================================================================

\connect pcs_audit

-- Create the audit schema — separates audit tables from any future extensions
CREATE SCHEMA IF NOT EXISTS audit;
GRANT USAGE ON SCHEMA audit TO pcs_app;
GRANT USAGE ON SCHEMA audit TO pcs_audit_writer;

-- pcs_audit_writer: INSERT only — cannot read, update, or delete
GRANT CONNECT ON DATABASE pcs_audit TO pcs_audit_writer;
GRANT INSERT ON ALL TABLES IN SCHEMA audit TO pcs_audit_writer;
ALTER DEFAULT PRIVILEGES IN SCHEMA audit
    GRANT INSERT ON TABLES TO pcs_audit_writer;

-- pcs_app: read-only access to audit (for compliance reports in the port authority portal)
GRANT CONNECT ON DATABASE pcs_audit TO pcs_app;
GRANT SELECT ON ALL TABLES IN SCHEMA audit TO pcs_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA audit
    GRANT SELECT ON TABLES TO pcs_app;

-- Revoke all from public — no implicit access for any future users
REVOKE ALL ON SCHEMA audit FROM PUBLIC;
REVOKE ALL ON DATABASE pcs_audit FROM PUBLIC;

-- =============================================================================
-- SECTION 5: Core audit table
-- Create the primary audit events table immediately so pcs_audit_writer
-- has a target on first startup — FastAPI audit middleware requires this.
-- =============================================================================

CREATE TABLE IF NOT EXISTS audit.audit_events (
    id              BIGSERIAL       PRIMARY KEY,
    event_time      TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    event_type      VARCHAR(100)    NOT NULL,  -- e.g. VESSEL_ARRIVAL, CARGO_RELEASED
    actor_id        VARCHAR(100)    NOT NULL,  -- user or service that triggered the event
    actor_type      VARCHAR(50)     NOT NULL,  -- STAKEHOLDER | SYSTEM | API
    resource_type   VARCHAR(100)    NOT NULL,  -- VESSEL | CARGO | CONTAINER | DECLARATION
    resource_id     VARCHAR(100)    NOT NULL,  -- ID of the affected resource
    action          VARCHAR(50)     NOT NULL,  -- CREATE | UPDATE | DELETE | APPROVE | REJECT
    old_value       JSONB,                     -- state before the action (NULL for CREATE)
    new_value       JSONB,                     -- state after the action (NULL for DELETE)
    ip_address      INET,                      -- source IP of the request
    session_id      VARCHAR(200),              -- JWT session identifier
    metadata        JSONB                      -- additional context (port_code, vessel_imo, etc.)
);

COMMENT ON TABLE audit.audit_events IS
    'Immutable audit log for all PCS state changes. '
    'INSERT-only for pcs_audit_writer. SELECT-only for pcs_app. '
    'No UPDATE or DELETE permitted. Retention: 7 years.';

-- Index for the most common audit queries:
-- "show all events for this vessel" and "show all events in this time range"
CREATE INDEX idx_audit_events_resource  ON audit.audit_events (resource_type, resource_id);
CREATE INDEX idx_audit_events_time      ON audit.audit_events (event_time DESC);
CREATE INDEX idx_audit_events_actor     ON audit.audit_events (actor_id, event_time DESC);

-- =============================================================================
-- SECTION 6: Revoke superuser-level access from pcs_app on pcs_audit
-- Belt-and-suspenders: ensure pcs_app cannot grant itself write access
-- =============================================================================

\connect pcs_audit

REVOKE INSERT, UPDATE, DELETE ON audit.audit_events FROM pcs_app;

-- Final sanity check — run this after init to confirm privileges are correct:
--   SELECT grantee, table_schema, table_name, privilege_type
--   FROM information_schema.role_table_grants
--   WHERE grantee IN ('pcs_app', 'pcs_audit_writer')
--   ORDER BY grantee, table_name, privilege_type;
