"""Install the current schema and migrate legacy ticket status constraints."""
from pathlib import Path
import sqlite3


def apply_schema(connection):
    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    # SQLite requires foreign keys to be disabled outside the rebuild transaction.
    connection.execute("PRAGMA foreign_keys = OFF")
    try:
        connection.executescript("BEGIN IMMEDIATE;")
        legacy = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'tickets'"
        ).fetchone()
        migration = ""
        if legacy and "'WAITING_ON_STUDENT'" not in legacy[0]:
            _, _, ticket_definition = schema.partition("CREATE TABLE IF NOT EXISTS tickets (")
            replacement = "CREATE TABLE tickets_upgrade (" + ticket_definition.split("\n);", 1)[0] + "\n);"
            migration = replacement + """
                CREATE TEMP TABLE saved_ticket_sequence AS
                    SELECT seq FROM sqlite_sequence WHERE name = 'tickets';
                INSERT INTO tickets_upgrade (
                    ticket_id, user_id, original_description, suggested_category,
                    corrected_category, status, created_at, updated_at
                )
                SELECT ticket_id, user_id, original_description, suggested_category,
                       corrected_category, status, created_at, updated_at FROM tickets;
                DROP TRIGGER IF EXISTS desk_notify_status;
                DROP TABLE tickets;
                ALTER TABLE tickets_upgrade RENAME TO tickets;
                INSERT INTO sqlite_sequence(name, seq)
                    SELECT 'tickets', seq FROM saved_ticket_sequence
                    WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name = 'tickets');
                UPDATE sqlite_sequence SET seq = max(seq, COALESCE(
                    (SELECT seq FROM saved_ticket_sequence), 0)) WHERE name = 'tickets';
                DROP TABLE saved_ticket_sequence;
            """
        # Execute complete statements individually. executescript would implicitly
        # commit the lock acquired above under sqlite3's legacy transaction mode.
        statement = ""
        for line in (migration + schema).splitlines(keepends=True):
            statement += line
            if sqlite3.complete_statement(statement):
                connection.execute(statement)
                statement = ""
        if connection.execute("PRAGMA foreign_key_check").fetchone():
            raise sqlite3.IntegrityError("Schema upgrade would leave invalid foreign keys.")
        connection.commit()
    finally:
        if connection.in_transaction:
            connection.rollback()
        connection.execute("PRAGMA foreign_keys = ON")
