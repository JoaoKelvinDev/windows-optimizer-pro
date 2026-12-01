-- Esquema inicial (ARCHITECTURE.md, seção 7).
-- Datas em ISO 8601 UTC (TEXT). Campos *_json guardam JSON serializado.

CREATE TABLE settings (
    key         TEXT PRIMARY KEY,
    value_json  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE scans (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at      TEXT NOT NULL,
    finished_at     TEXT,
    status          TEXT NOT NULL CHECK (status IN ('running', 'completed', 'partial', 'failed', 'cancelled')),
    engine_version  TEXT NOT NULL,
    system_json     TEXT,
    errors_json     TEXT
);

CREATE TABLE scan_modules (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    scan_id      INTEGER NOT NULL REFERENCES scans(id) ON DELETE CASCADE,
    module       TEXT NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('pending', 'running', 'completed', 'partial', 'failed', 'skipped')),
    duration_ms  INTEGER,
    error        TEXT
);
CREATE INDEX idx_scan_modules_scan ON scan_modules(scan_id);

CREATE TABLE findings (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    scan_id          INTEGER NOT NULL REFERENCES scans(id) ON DELETE CASCADE,
    module           TEXT NOT NULL,
    target_type      TEXT NOT NULL,
    target_id        TEXT NOT NULL,
    data_json        TEXT NOT NULL,
    classification   TEXT NOT NULL,
    risk             TEXT NOT NULL CHECK (risk IN ('low', 'moderate', 'high', 'unknown', 'protected')),
    confidence       TEXT NOT NULL CHECK (confidence IN ('low', 'medium', 'high')),
    evidence_json    TEXT NOT NULL
);
CREATE INDEX idx_findings_scan ON findings(scan_id, module);

CREATE TABLE recommendations (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    finding_id        INTEGER NOT NULL REFERENCES findings(id) ON DELETE CASCADE,
    action            TEXT NOT NULL,
    reason            TEXT NOT NULL,
    benefit           TEXT,
    side_effects      TEXT,
    reversible        INTEGER NOT NULL CHECK (reversible IN (0, 1)),
    requires_admin    INTEGER NOT NULL CHECK (requires_admin IN (0, 1)),
    priority          INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_recommendations_finding ON recommendations(finding_id);

CREATE TABLE metric_samples (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    cpu_pct     REAL,
    ram_pct     REAL,
    disk_pct    REAL
);
CREATE INDEX idx_metric_samples_ts ON metric_samples(ts);

CREATE TABLE plans (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at    TEXT NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('draft', 'reviewed', 'authorized', 'executing', 'done', 'partial', 'cancelled', 'failed')),
    content_hash  TEXT NOT NULL,
    token_hash    TEXT,
    expires_at    TEXT,
    authorized_at TEXT,
    finished_at   TEXT
);

CREATE TABLE plan_items (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id             INTEGER NOT NULL REFERENCES plans(id) ON DELETE CASCADE,
    recommendation_id   INTEGER REFERENCES recommendations(id),
    operation_type      TEXT NOT NULL,
    target              TEXT NOT NULL,
    fingerprint_json    TEXT NOT NULL,
    risk                TEXT NOT NULL CHECK (risk IN ('low', 'moderate', 'high')),
    requires_admin      INTEGER NOT NULL CHECK (requires_admin IN (0, 1)),
    confirm_phrase      TEXT
);
CREATE INDEX idx_plan_items_plan ON plan_items(plan_id);

CREATE TABLE operations (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_item_id       INTEGER NOT NULL REFERENCES plan_items(id),
    started_at         TEXT NOT NULL,
    finished_at        TEXT,
    result             TEXT NOT NULL CHECK (result IN ('running', 'success', 'failed', 'skipped_changed', 'skipped_blocked', 'cancelled')),
    state_before_json  TEXT,
    state_after_json   TEXT,
    error              TEXT,
    bytes_measured     INTEGER
);
CREATE INDEX idx_operations_item ON operations(plan_item_id);

CREATE TABLE backups (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    operation_id    INTEGER NOT NULL REFERENCES operations(id),
    kind            TEXT NOT NULL CHECK (kind IN ('registry', 'service', 'power', 'file', 'scheduled_task', 'other')),
    original_json   TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    restored_at     TEXT
);
CREATE INDEX idx_backups_operation ON backups(operation_id);

CREATE TABLE quarantine_items (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    operation_id     INTEGER NOT NULL REFERENCES operations(id),
    original_path    TEXT NOT NULL,
    quarantine_path  TEXT NOT NULL,
    size_bytes       INTEGER NOT NULL,
    sha256           TEXT NOT NULL,
    mtime            TEXT,
    attributes       INTEGER,
    created_at       TEXT NOT NULL,
    restored_at      TEXT
);
CREATE INDEX idx_quarantine_operation ON quarantine_items(operation_id);
