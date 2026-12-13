

-- AI-ASSISTED IT SUPPORT REQUEST & KNOWLEDGE PORTAL
-- DATABASE SCHEMA (SQLite)

-- Enable foreign key enforcement for this connection
PRAGMA foreign_keys = ON;

-- 1. USERS
-- Store student, staff and IT support accounts

CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'STUDENT'
        CHECK (role IN ('STUDENT', 'STAFF', 'IT_SUPPORT')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 2. TICKETS
-- Store support requests and AI classification results

CREATE TABLE IF NOT EXISTS tickets (
    ticket_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    original_description TEXT NOT NULL
        CHECK (length(trim(original_description)) > 0),

    suggested_category TEXT
        CHECK (suggested_category IN
            ('ACCOUNT', 'SOFTWARE', 'NETWORK', 'AUDIO')),

    corrected_category TEXT
        CHECK (corrected_category IN
            ('ACCOUNT', 'SOFTWARE', 'NETWORK', 'AUDIO')),

    status TEXT NOT NULL DEFAULT 'OPEN'
        CHECK (status IN
            ('OPEN', 'IN_PROGRESS', 'RESOLVED', 'CLOSED')),

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (user_id)
        REFERENCES users(user_id)
);

-- 3. KNOWLEDGE GUIDES
-- Store troubleshooting information
-- Guides are matched to tickets using category

CREATE TABLE IF NOT EXISTS knowledge_guides (
    guide_id INTEGER PRIMARY KEY AUTOINCREMENT,

    category TEXT NOT NULL
        CHECK (category IN
            ('ACCOUNT', 'SOFTWARE', 'NETWORK', 'AUDIO')),

    title TEXT NOT NULL,
    troubleshooting_steps TEXT NOT NULL,
    source_reference TEXT NOT NULL,

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 4. TICKET HISTORY
-- Record category corrections and ticket status changes

CREATE TABLE IF NOT EXISTS ticket_history (
    history_id INTEGER PRIMARY KEY AUTOINCREMENT,

    ticket_id INTEGER NOT NULL,
    changed_by INTEGER NOT NULL,

    field_changed TEXT NOT NULL
        CHECK (field_changed IN ('corrected_category', 'status')),

    old_value TEXT,
    new_value TEXT,

    changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (ticket_id)
        REFERENCES tickets(ticket_id),

    FOREIGN KEY (changed_by)
        REFERENCES users(user_id)
);

-- 5. INDEXES
-- Improve database query performance

CREATE INDEX IF NOT EXISTS idx_tickets_user
    ON tickets(user_id);

CREATE INDEX IF NOT EXISTS idx_tickets_status
    ON tickets(status);

CREATE INDEX IF NOT EXISTS idx_guides_category
    ON knowledge_guides(category);

CREATE INDEX IF NOT EXISTS idx_history_ticket
    ON ticket_history(ticket_id);

-- Additional index for looking up history by user
CREATE INDEX IF NOT EXISTS idx_history_changed_by
    ON ticket_history(changed_by);

-- 6. AUTOMATIC TICKET TIMESTAMP UPDATE

DROP TRIGGER IF EXISTS tickets_updated_at;

CREATE TRIGGER tickets_updated_at
AFTER UPDATE ON tickets
FOR EACH ROW
WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE tickets
    SET updated_at = CURRENT_TIMESTAMP
    WHERE ticket_id = NEW.ticket_id;
END;

-- 7. AUTOMATIC KNOWLEDGE GUIDE TIMESTAMP UPDATE

DROP TRIGGER IF EXISTS guides_updated_at;

CREATE TRIGGER guides_updated_at
AFTER UPDATE ON knowledge_guides
FOR EACH ROW
WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE knowledge_guides
    SET updated_at = CURRENT_TIMESTAMP
    WHERE guide_id = NEW.guide_id;
END;


