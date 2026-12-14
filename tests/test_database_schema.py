from pathlib import Path
import sqlite3
import unittest

from database_schema import apply_schema


class DatabaseSchemaTests(unittest.TestCase):
    def test_upgrade_preserves_legacy_ticket_and_children(self):
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        schema = Path(__file__).resolve().parents[1].joinpath("schema.sql").read_text(encoding="utf-8")
        connection.executescript(schema.replace(", 'WAITING_ON_STUDENT'", ""))
        connection.execute("INSERT INTO users VALUES (1,'Student','s@example.test','unused','STUDENT',CURRENT_TIMESTAMP)")
        connection.execute("INSERT INTO tickets(ticket_id,user_id,original_description) VALUES (8,1,'Wi-Fi issue')")
        connection.execute("INSERT INTO desk_replies(ticket_id,author,body,internal) VALUES (8,1,'Still broken',0)")
        connection.execute("INSERT INTO desk_routing VALUES (8,NULL,'HIGH')")
        connection.execute("UPDATE sqlite_sequence SET seq=20 WHERE name='tickets'")
        connection.commit()
        for _ in range(2):
            apply_schema(connection)
        self.assertEqual(connection.execute("SELECT original_description FROM tickets").fetchone(), ("Wi-Fi issue",))
        self.assertEqual(connection.execute("SELECT body FROM desk_replies WHERE ticket_id=8").fetchone(), ("Still broken",))
        self.assertEqual(connection.execute("SELECT priority FROM desk_routing WHERE ticket_id=8").fetchone(), ("HIGH",))
        self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone(), (1,))
        connection.execute("UPDATE tickets SET status='WAITING_ON_STUDENT' WHERE ticket_id=8")
        self.assertEqual(connection.execute("INSERT INTO tickets(user_id,original_description) VALUES (1,'New issue')").lastrowid, 21)
