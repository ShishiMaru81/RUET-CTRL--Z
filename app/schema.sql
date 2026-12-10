CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    config_json TEXT NOT NULL,
    last_seq TEXT NOT NULL DEFAULT '0',
    last_ts INTEGER,
    rules_seq TEXT,
    ended INTEGER NOT NULL DEFAULT 0 CHECK (ended IN (0, 1)),
    FOREIGN KEY (session_id, rules_seq) REFERENCES rulesets(session_id, installed_seq)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS accounts (
    session_id TEXT NOT NULL REFERENCES sessions,
    account_id TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    balance TEXT NOT NULL CHECK (balance <> '' AND balance NOT GLOB '*[^0-9]*'),
    frozen INTEGER NOT NULL DEFAULT 0 CHECK (frozen IN (0, 1)),
    PRIMARY KEY (session_id, account_id),
    UNIQUE (session_id, customer_id)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS rulesets (
    session_id TEXT NOT NULL REFERENCES sessions,
    installed_seq TEXT NOT NULL,
    compiled_json TEXT NOT NULL,
    PRIMARY KEY (session_id, installed_seq),
    FOREIGN KEY (session_id, installed_seq) REFERENCES events(session_id, seq)
        DEFERRABLE INITIALLY DEFERRED
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS events (
    session_id TEXT NOT NULL REFERENCES sessions,
    seq TEXT NOT NULL,
    happened_at INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    account_id TEXT,
    customer_id TEXT,
    device_id TEXT,
    card_id TEXT,
    payee_id TEXT,
    beneficiary_id TEXT,
    payload TEXT NOT NULL,
    http_status INTEGER NOT NULL CHECK (http_status IN (200, 422)),
    response TEXT NOT NULL,
    PRIMARY KEY (session_id, seq)
) WITHOUT ROWID;

CREATE INDEX IF NOT EXISTS event_account_history ON events (session_id, account_id, happened_at);
CREATE INDEX IF NOT EXISTS event_customer_history ON events (session_id, customer_id, happened_at);
CREATE INDEX IF NOT EXISTS event_device_history ON events (session_id, device_id, happened_at);
CREATE INDEX IF NOT EXISTS event_card_history ON events (session_id, card_id, happened_at);
CREATE INDEX IF NOT EXISTS event_payee_history ON events (session_id, payee_id, happened_at);
CREATE INDEX IF NOT EXISTS event_beneficiary_history ON events (session_id, beneficiary_id, happened_at);

CREATE TABLE IF NOT EXISTS skipped_ranges (
    session_id TEXT NOT NULL REFERENCES sessions,
    first_seq TEXT NOT NULL,
    last_seq TEXT NOT NULL,
    PRIMARY KEY (session_id, first_seq)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS holds (
    session_id TEXT NOT NULL,
    ref_seq TEXT NOT NULL,
    sender TEXT NOT NULL,
    receiver TEXT,
    amount TEXT NOT NULL CHECK (amount NOT IN ('', '0') AND amount NOT GLOB '*[^0-9]*'),
    resolution TEXT CHECK (resolution IN ('FRAUD', 'LEGIT')),
    PRIMARY KEY (session_id, ref_seq),
    FOREIGN KEY (session_id, sender) REFERENCES accounts(session_id, account_id),
    FOREIGN KEY (session_id, receiver) REFERENCES accounts(session_id, account_id),
    FOREIGN KEY (session_id, ref_seq) REFERENCES events(session_id, seq)
        DEFERRABLE INITIALLY DEFERRED
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS hold_usage (
    session_id TEXT NOT NULL REFERENCES sessions,
    local_hour TEXT NOT NULL,
    used INTEGER NOT NULL CHECK (used > 0),
    PRIMARY KEY (session_id, local_hour)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS confirmed_fraud (
    session_id TEXT NOT NULL REFERENCES sessions,
    payee_id TEXT NOT NULL,
    PRIMARY KEY (session_id, payee_id)
) WITHOUT ROWID;
