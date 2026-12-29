-- Project 16: n8n Employee IT Onboarding Metadata & Audit Schema (v1.0.0)

CREATE TABLE IF NOT EXISTS onboarding_runs (
    id SERIAL PRIMARY KEY,
    employee_id VARCHAR(64) NOT NULL UNIQUE,
    full_name VARCHAR(160) NOT NULL,
    email VARCHAR(190) NOT NULL UNIQUE,
    role VARCHAR(40) NOT NULL,
    department VARCHAR(80) NOT NULL,
    manager_email VARCHAR(190) NOT NULL,
    idp_provider VARCHAR(32) NOT NULL DEFAULT 'google_workspace',
    connector_mode VARCHAR(16) NOT NULL DEFAULT 'mock',
    start_date VARCHAR(32) NOT NULL,
    location VARCHAR(80) NOT NULL DEFAULT 'Remote',
    status VARCHAR(32) NOT NULL DEFAULT 'in_progress',
    provisioned_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    retry_count INTEGER NOT NULL DEFAULT 0,
    replay_count INTEGER NOT NULL DEFAULT 0,
    total_duration_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS provisioned_accounts (
    id SERIAL PRIMARY KEY,
    employee_id VARCHAR(64) NOT NULL REFERENCES onboarding_runs(employee_id) ON DELETE CASCADE,
    system_name VARCHAR(32) NOT NULL,
    provider_detail VARCHAR(64) NOT NULL,
    external_id VARCHAR(128) NOT NULL,
    status VARCHAR(24) NOT NULL,
    assigned_entitlements JSONB NOT NULL DEFAULT '[]'::jsonb,
    latency_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    error_message TEXT,
    provisioned_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (employee_id, system_name)
);

CREATE TABLE IF NOT EXISTS laptop_tasks (
    id SERIAL PRIMARY KEY,
    employee_id VARCHAR(64) NOT NULL UNIQUE REFERENCES onboarding_runs(employee_id) ON DELETE CASCADE,
    jira_ticket_key VARCHAR(40) NOT NULL UNIQUE,
    asset_tag VARCHAR(48) NOT NULL UNIQUE,
    laptop_model VARCHAR(140) NOT NULL,
    mdm_profile VARCHAR(64) NOT NULL,
    hardware_mfa VARCHAR(80) NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'queued',
    subtasks JSONB NOT NULL DEFAULT '[]'::jsonb,
    sla_due_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS connector_events (
    id SERIAL PRIMARY KEY,
    employee_id VARCHAR(64) NOT NULL,
    action VARCHAR(40) NOT NULL,
    system_name VARCHAR(32) NOT NULL,
    outcome VARCHAR(24) NOT NULL,
    latency_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    detail JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS hmac_alerts (
    id SERIAL PRIMARY KEY,
    event_type VARCHAR(48) NOT NULL,
    severity VARCHAR(24) NOT NULL,
    employee_id VARCHAR(64),
    title VARCHAR(200) NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    signature_sha256 VARCHAR(128) NOT NULL,
    verified BOOLEAN NOT NULL DEFAULT TRUE,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS watchdog_checks (
    id SERIAL PRIMARY KEY,
    hub_health_code INTEGER NOT NULL,
    pg_ok BOOLEAN NOT NULL,
    partial_failed_count INTEGER NOT NULL DEFAULT 0,
    overdue_laptops_count INTEGER NOT NULL DEFAULT 0,
    status VARCHAR(24) NOT NULL,
    latency_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    checked_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_onboarding_runs_status ON onboarding_runs(status);
CREATE INDEX IF NOT EXISTS idx_onboarding_runs_role ON onboarding_runs(role);
CREATE INDEX IF NOT EXISTS idx_provisioned_accounts_emp ON provisioned_accounts(employee_id);
CREATE INDEX IF NOT EXISTS idx_connector_events_emp ON connector_events(employee_id);
CREATE INDEX IF NOT EXISTS idx_connector_events_sys ON connector_events(system_name);
CREATE INDEX IF NOT EXISTS idx_hmac_alerts_received ON hmac_alerts(received_at DESC);
