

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
            ('OPEN', 'IN_PROGRESS', 'WAITING_ON_STUDENT', 'RESOLVED', 'CLOSED')),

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

CREATE TABLE IF NOT EXISTS desk_routing (
    ticket_id INTEGER PRIMARY KEY REFERENCES tickets(ticket_id),
    assignee INTEGER REFERENCES users(user_id),
    priority TEXT NOT NULL CHECK(priority IN ('LOW', 'NORMAL', 'HIGH', 'URGENT'))
);

CREATE TABLE IF NOT EXISTS desk_routing_history (
    event_id INTEGER PRIMARY KEY,
    ticket_id INTEGER NOT NULL REFERENCES tickets(ticket_id),
    actor INTEGER NOT NULL REFERENCES users(user_id),
    old_assignee INTEGER REFERENCES users(user_id),
    new_assignee INTEGER REFERENCES users(user_id),
    old_priority TEXT NOT NULL,
    new_priority TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS desk_replies (
    reply_id INTEGER PRIMARY KEY,
    ticket_id INTEGER NOT NULL REFERENCES tickets(ticket_id),
    author INTEGER NOT NULL REFERENCES users(user_id),
    body TEXT NOT NULL,
    internal INTEGER NOT NULL CHECK(internal IN (0, 1)),
    guide_id INTEGER REFERENCES knowledge_guides(guide_id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_desk_replies_ticket ON desk_replies(ticket_id, reply_id);

CREATE TABLE IF NOT EXISTS desk_guide_state (
    guide_id INTEGER PRIMARY KEY REFERENCES knowledge_guides(guide_id),
    state TEXT NOT NULL CHECK(state IN ('DRAFT', 'PUBLISHED', 'ARCHIVED'))
);

CREATE TABLE IF NOT EXISTS desk_notifications (
    notification_id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id),
    ticket_id INTEGER NOT NULL REFERENCES tickets(ticket_id),
    message TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    read_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_desk_notifications_user
    ON desk_notifications(user_id, read_at, notification_id);

DROP TRIGGER IF EXISTS desk_notify_status;
CREATE TRIGGER desk_notify_status
AFTER INSERT ON ticket_history
WHEN NEW.field_changed = 'status' AND NEW.new_value IS NOT NULL AND NEW.old_value IS NOT NEW.new_value
    AND EXISTS (SELECT 1 FROM users WHERE user_id = NEW.changed_by AND role = 'IT_SUPPORT')
BEGIN
    INSERT INTO desk_notifications(user_id, ticket_id, message)
    SELECT user_id, ticket_id, 'Ticket status changed to ' || replace(NEW.new_value, '_', ' ')
    FROM tickets WHERE ticket_id = NEW.ticket_id;
END;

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


