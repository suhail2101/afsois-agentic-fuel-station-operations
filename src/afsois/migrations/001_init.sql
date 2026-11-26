-- AFSOIS event store (SQLite dialect for the reference prototype).
-- Verified history is never overwritten: corrections are new events that
-- reference the event they reverse. Triggers block UPDATE and DELETE.

CREATE TABLE IF NOT EXISTS events (
    seq               INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id          TEXT NOT NULL UNIQUE,
    idempotency_key   TEXT NOT NULL UNIQUE,
    event_type        TEXT NOT NULL,
    station_id        TEXT NOT NULL,
    tank_id           TEXT,
    business_date     TEXT,
    payload           TEXT NOT NULL,          -- canonical JSON
    payload_hash      TEXT NOT NULL,          -- SHA-256 of payload
    recorded_by       TEXT NOT NULL,
    recorded_at       TEXT NOT NULL,
    reverses_event_id TEXT REFERENCES events(event_id)
);
CREATE INDEX IF NOT EXISTS ix_events_tank_date ON events (tank_id, business_date, event_type);

CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
BEGIN SELECT RAISE(ABORT, 'events are append-only; record a correction event instead'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
BEGIN SELECT RAISE(ABORT, 'events are append-only; record a correction event instead'); END;

CREATE TABLE IF NOT EXISTS audit_log (
    seq        INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         TEXT NOT NULL,
    actor      TEXT NOT NULL,
    action     TEXT NOT NULL,
    ref        TEXT,
    detail     TEXT NOT NULL,
    prev_hash  TEXT NOT NULL,
    curr_hash  TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;

CREATE TABLE IF NOT EXISTS approvals (
    approval_id     TEXT PRIMARY KEY,
    action_type     TEXT NOT NULL,
    payload         TEXT NOT NULL,
    payload_hash    TEXT NOT NULL,
    requester       TEXT NOT NULL,
    rationale       TEXT NOT NULL,
    evidence_refs   TEXT NOT NULL,
    policy_version  TEXT NOT NULL,
    risk_tier       TEXT NOT NULL,
    expires_at      TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'PENDING',   -- PENDING | APPROVED | REJECTED | EXECUTED
    decided_by      TEXT,
    decided_at      TEXT
);
