import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from html.parser import HTMLParser

import app as portal
from auth_fixtures import student_client


class EscalationForm(HTMLParser):

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)

        if tag == "input" and attrs.get("name") == "description_json":
            self.value = attrs["value"]


class TroubleshootingGuidanceTests(TestCase):

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.database = Path(self.temp.name) / "test.db"

        with closing(sqlite3.connect(self.database)) as db, db:
            schema = Path(portal.app.root_path) / "schema.sql"

            db.executescript(
                schema.read_text(encoding="utf-8-sig")
            )

            db.execute("""
                INSERT INTO users (
                    full_name, email, password_hash, role
                )
                VALUES (?, ?, ?, ?)
            """, (
                "Demo Student",
                portal.DEMO_EMAIL,
                "test",
                "STUDENT"
            ))

        self.database_patch = patch.object(
            portal, "DATABASE", self.database
        )

        self.database_patch.start()
        self.addCleanup(self.database_patch.stop)

        self.classifier_patch = patch.object(
            portal, "classify", return_value="NETWORK"
        )

        self.classifier_patch.start()
        self.addCleanup(self.classifier_patch.stop)

        self.client = student_client(portal)

        self.description = (
            "My laptop cannot connect to Wi-Fi.\r\n"
            "The connection stopped working."
        )

    def insert_guide(self):

        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("""
                INSERT INTO knowledge_guides (
                    category, title,
                    troubleshooting_steps,
                    source_reference
                )
                VALUES (?, ?, ?, ?)
            """, (
                "NETWORK",
                "Network Test Guide",
                "Check your network connection.",
                "Private guide fixture"
            ))

    def ticket_count(self):

        with closing(sqlite3.connect(self.database)) as db:
            return db.execute(
                "SELECT COUNT(*) FROM tickets"
            ).fetchone()[0]

    def test_01_missing_guide_fallback(self):

        response = self.client.post(
            "/suggestions",
            data={"description": self.description}
        )

        self.assertEqual(response.status_code, 200)

        self.assertIn(
            b"General Troubleshooting Advice",
            response.data
        )

        self.assertIn(
            b"Restart the affected device or application",
            response.data
        )

        self.assertNotIn(
            b'id="guide-source"',
            response.data
        )

        self.assertEqual(self.ticket_count(), 0)

    def test_02_stored_guide_display(self):

        self.insert_guide()

        response = self.client.post(
            "/suggestions",
            data={"description": self.description}
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Network Test Guide", response.data)
        self.assertIn(b"Check your network connection.", response.data)
        # Internal source references must not be displayed.
        self.assertNotIn(b"Private guide fixture", response.data)
        self.assertNotIn(b"Source Reference:", response.data)
        self.assertNotIn(b'id="guide-source"', response.data)

        self.assertNotIn(
            b"General Troubleshooting Advice",
            response.data
        )

    def test_03_original_description_preserved(self):

        response = self.client.post(
            "/suggestions",
            data={"description": self.description}
        )

        form = EscalationForm()
        form.feed(response.get_data(as_text=True))

        self.assertEqual(
            json.loads(form.value),
            self.description
        )

    def test_04_resolved_workflow(self):

        self.insert_guide()

        before = self.ticket_count()

        response = self.client.post(
            "/suggestions",
            data={"description": self.description}
        )

        self.assertEqual(response.status_code, 200)

        response = self.client.get("/resolved")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.ticket_count(), before)

    def test_05_escalation_workflow(self):

        self.insert_guide()

        response = self.client.post(
            "/suggestions",
            data={"description": self.description}
        )

        self.assertEqual(self.ticket_count(), 0)

        form = EscalationForm()
        form.feed(response.get_data(as_text=True))

        response = self.client.post(
            "/escalate",
            data={"description_json": form.value}
        )

        self.assertEqual(response.status_code, 201)
        self.assertIn(b'id="ticket-id"', response.data)
        self.assertEqual(self.ticket_count(), 1)

        with closing(sqlite3.connect(self.database)) as db:

            ticket = db.execute("""
                SELECT original_description,
                       suggested_category,
                       status,
                       created_at
                FROM tickets
            """).fetchone()

        self.assertEqual(ticket[0], self.description)
        self.assertEqual(ticket[1], "NETWORK")
        self.assertEqual(ticket[2], "OPEN")
        self.assertIsNotNone(ticket[3])

    def test_06_database_persistence(self):

        self.insert_guide()

        response = self.client.post(
            "/escalate",
            data={"description": self.description}
        )

        self.assertEqual(response.status_code, 201)

        with closing(sqlite3.connect(self.database)) as db:

            guide = db.execute("""
            SELECT title, category, source_reference
            FROM knowledge_guides
            """).fetchone()

            ticket = db.execute("""
                SELECT original_description,
                       suggested_category,
                       status
                FROM tickets
            """).fetchone()

        self.assertEqual(
            guide,
            ("Network Test Guide", "NETWORK", "Private guide fixture")
        )

        self.assertEqual(
            ticket,
            (self.description, "NETWORK", "OPEN")
        )

        new_client = student_client(portal)

        response = new_client.post(
            "/suggestions",
            data={"description": self.description}
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Network Test Guide", response.data)

    def test_07_database_failure_handling(self):

        missing = Path(self.temp.name) / "missing.db"

        with patch.object(portal, "DATABASE", missing):

            with self.assertLogs(portal.app.logger, "ERROR"):

                response = self.client.post(
                    "/suggestions",
                    data={"description": self.description}
                )

            self.assertEqual(response.status_code, 503)

            self.assertIn(
                b"Suggestions temporarily unavailable",
                response.data
            )
