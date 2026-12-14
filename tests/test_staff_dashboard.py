"""Joseph's 22 dashboard tests adapted to the shared Task 4.3 access policy.

Adaptations: shared login text; general STAFF rejected; signed-out POST=401;
forged/unknown fields rejected rather than silently ignored. Business checks
for corrections, original data, audit history and rollback are retained.
"""

import sqlite3
from contextlib import closing
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch
from werkzeug.security import generate_password_hash

import app as portal


BASE_DIR = Path(__file__).resolve().parents[1]


class StaffDashboardTests(unittest.TestCase):

    def setUp(self):

        # Create an isolated database for each test.
        self.temp_dir = tempfile.TemporaryDirectory()

        self.db_path = (
            Path(self.temp_dir.name)
            / "test_support_portal.db"
        )

        self.db_patch = patch.object(
            portal,
            "DATABASE",
            self.db_path
        )

        self.db_patch.start()

        self.addCleanup(self.temp_dir.cleanup)
        self.addCleanup(self.db_patch.stop)

        self.config_patch = patch.dict(
            portal.app.config,
            {
                "TESTING": True,
                "SECRET_KEY": "dashboard-test-key"
            }
        )

        self.config_patch.start()
        self.addCleanup(self.config_patch.stop)

        self.client = portal.app.test_client()

        self.original_description = (
            "I cannot connect to the university Wi-Fi network."
        )

        password_hash = generate_password_hash(
            "DemoPass123!"
        )

        conn = sqlite3.connect(self.db_path)

        try:

            conn.execute("PRAGMA foreign_keys = ON")

            schema = (
                BASE_DIR / "schema.sql"
            ).read_text(encoding="utf-8")

            conn.executescript(schema)

            users = [
                (
                    "Demo Student",
                    "student@example.com",
                    password_hash,
                    "STUDENT"
                ),
                (
                    "Demo Staff",
                    "staff@example.com",
                    password_hash,
                    "STAFF"
                ),
                (
                    "Demo IT Support",
                    "support@example.com",
                    password_hash,
                    "IT_SUPPORT"
                )
            ]

            conn.executemany(
                """
                INSERT INTO users (
                    full_name,
                    email,
                    password_hash,
                    role
                )
                VALUES (?, ?, ?, ?)
                """,
                users
            )

            cursor = conn.execute(
                """
                INSERT INTO tickets (
                    user_id,
                    original_description,
                    suggested_category,
                    status
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    1,
                    self.original_description,
                    "NETWORK",
                    "OPEN"
                )
            )

            self.ticket_id = cursor.lastrowid

            conn.commit()

        finally:

            conn.close()


    # ======================================
    # TEST HELPER FUNCTIONS
    # ======================================

    def query(self, sql, parameters=()):

        conn = sqlite3.connect(self.db_path)

        conn.row_factory = sqlite3.Row

        try:

            return conn.execute(
                sql,
                parameters
            ).fetchall()

        finally:

            conn.close()


    def csrf(self):

        with self.client.session_transaction() as session:

            return session.get("csrf_token")

    def test_triage_filters_and_pagination(self):
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute("UPDATE tickets SET corrected_category = 'SOFTWARE' WHERE ticket_id = ?", (self.ticket_id,))
            conn.executemany(
                "INSERT INTO tickets (user_id, original_description, suggested_category, status) VALUES (1, ?, 'NETWORK', 'OPEN')",
                [(f"Queue fixture {index:02}",) for index in range(21)],
            )
        self.login()
        result = self.client.get("/staff/dashboard?q=Wi-Fi&status=OPEN&category=SOFTWARE")
        self.assertIn(b"1 matching ticket", result.data)
        self.assertIn(b"university Wi-Fi network", result.data)
        self.assertNotIn(b"Queue fixture", result.data)
        empty = self.client.get("/staff/tickets?q=Wi-Fi&category=NETWORK")
        self.assertIn(b"No tickets match these filters.", empty.data)
        page = self.client.get("/staff/tickets?q=Queue&page=99")
        self.assertIn(b"Page 2 of 2", page.data)
        self.assertIn(b"Queue fixture 00", page.data)
        self.assertNotIn(b"Queue fixture 20", page.data)
        self.assertEqual(self.client.get("/staff/tickets?status=INVALID").status_code, 400)

    def test_knowledge_search_and_access(self):
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute(
                """INSERT INTO knowledge_guides (category, title, troubleshooting_steps, source_reference)
                   VALUES ('NETWORK', 'Connectivity', 'Check Ethernet settings.', 'internal-fixture')"""
            )
        self.assertEqual(self.client.get("/student/knowledge").status_code, 302)
        with self.client.session_transaction() as state:
            state["user_id"] = 1
        result = self.client.get("/student/knowledge?q=ethernet&category=NETWORK")
        self.assertIn(b"Connectivity", result.data)
        self.assertNotIn(b"Connectivity", self.client.get("/student/knowledge?category=AUDIO").data)
        detail = self.client.get("/student/knowledge/1")
        self.assertIn(b"Check Ethernet settings.", detail.data)
        self.assertNotIn(b"internal-fixture", detail.data)
        self.assertEqual(self.client.get("/student/knowledge/999").status_code, 404)
        self.assertEqual(self.client.get("/staff/dashboard?q=fixture").status_code, 403)

    def test_self_registration_and_staff_provisioning(self):
        self.assertEqual(self.client.get('/student/register').status_code, 200)
        payload = dict(csrf_token=self.csrf(), full_name='New Student',
                       registration_email='New.Student@example.test',
                       password='demonstration-password', confirm_password='demonstration-password')
        self.assertEqual(self.client.post('/student/register', data=dict(payload, role='IT_SUPPORT')).status_code, 400)
        missing_token = dict(payload, csrf_token='')
        self.assertEqual(self.client.post('/student/register', data=missing_token).status_code, 400)
        self.assertEqual(self.client.post('/student/register', data=payload).status_code, 302)
        self.assertEqual(self.client.post('/student/register', data=payload).status_code, 409)
        account = self.query("SELECT role, password_hash FROM users WHERE email = 'new.student@example.test'")[0]
        self.assertEqual(account['role'], 'STUDENT')
        self.assertNotEqual(account['password_hash'], payload['password'])
        self.assertEqual(self.client.post('/student/login', data=dict(
            csrf_token=self.csrf(), email='new.student@example.test', password=payload['password']
        )).status_code, 302)
        self.assertEqual(self.client.get('/staff/dashboard').status_code, 403)
        result = portal.app.test_cli_runner().invoke(args=['create-staff'],
            input='Staff Fixture\nnew.staff@example.test\nlong-demo-password\nlong-demo-password\n')
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(self.query("SELECT role FROM users WHERE email = 'new.staff@example.test'")[0]['role'], 'IT_SUPPORT')

    def test_waiting_reply_and_owner_reopen(self):
        self.login()
        token = self.csrf()
        staff_status = f"/staff/tickets/{self.ticket_id}/status"
        path = f"/student/tickets/{self.ticket_id}/conversation"
        staff_path = f"/staff/tickets/{self.ticket_id}/conversation"
        student = portal.app.test_client()
        with student.session_transaction() as state:
            state.update(user_id=1, csrf_token=token)

        def staff_set(status):
            return self.client.post(staff_status, data=dict(csrf_token=token, status=status))

        def student_post(action, body):
            return student.post(path, data=dict(csrf_token=token, action=action, body=body))

        self.assertEqual(staff_set("WAITING_ON_STUDENT").status_code, 302)
        self.assertIn(b"Waiting On Student", student.get(path).data)
        self.assertEqual(self.client.post(staff_path, data=dict(
            csrf_token=token, action="reply", body="Private note", internal="1"
        )).status_code, 302)
        self.assertEqual(self.query("SELECT status FROM tickets")[0][0], "WAITING_ON_STUDENT")
        self.assertEqual(student_post("reply", "My Wi-Fi drops every hour.").status_code, 302)
        self.assertEqual(student_post("reopen", "Still broken").status_code, 409)
        self.assertEqual(staff_set("RESOLVED").status_code, 302)
        self.assertEqual(student_post("reopen", "  ").status_code, 400)
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            stranger = conn.execute("""
                INSERT INTO users(full_name,email,password_hash,role)
                VALUES ('Other student','other@example.test','unused','STUDENT')
            """).lastrowid
        with student.session_transaction() as state:
            state["user_id"] = stranger
        self.assertEqual(student_post("reopen", "Not my ticket").status_code, 404)
        with student.session_transaction() as state:
            state["user_id"] = 1
        self.assertEqual(student_post("reopen", "The problem returned.").status_code, 302)
        self.assertEqual(student_post("reopen", "Duplicate submit").status_code, 409)
        self.assertEqual(self.query("SELECT status FROM tickets")[0][0], "IN_PROGRESS")
        self.assertEqual([tuple(row) for row in self.query("""
            SELECT changed_by, old_value, new_value FROM ticket_history ORDER BY history_id
        """)], [(3, "OPEN", "WAITING_ON_STUDENT"), (1, "WAITING_ON_STUDENT", "IN_PROGRESS"),
                (3, "IN_PROGRESS", "RESOLVED"), (1, "RESOLVED", "IN_PROGRESS")])
        self.assertIn(b"The problem returned.", student.get(path).data)
        history_page = student.get(f"/student/tickets/{self.ticket_id}").data
        self.assertIn("<strong>IT support</strong> — status: OPEN → WAITING_ON_STUDENT".encode(), history_page)
        self.assertIn("<strong>You</strong> — status: WAITING_ON_STUDENT → IN_PROGRESS".encode(), history_page)
        self.assertIn("<strong>You</strong> — status: RESOLVED → IN_PROGRESS".encode(), history_page)
        self.assertIn(b"Student reopened the ticket", self.client.get("/staff/updates").data)

    def test_help_desk_workflow(self):
        staff_path = f"/staff/tickets/{self.ticket_id}/conversation"
        student_path = f"/student/tickets/{self.ticket_id}/conversation"
        self.login()
        token = self.csrf()

        def post(client, path, **fields):
            return client.post(path, data=dict(csrf_token=token, **fields))

        self.assertEqual(post(self.client, staff_path, action="route", assignee="me", priority="HIGH").status_code, 302)
        self.assertIn(b"High / Demo IT Support", self.client.get("/staff/tickets?queue=mine").data)
        self.assertIn(b"No tickets match", self.client.get("/staff/tickets?queue=unassigned").data)
        self.assertIn(b"Routing history", self.client.get(staff_path).data)
        article = dict(title="Wi-Fi recovery", steps="Reconnect to Wi-Fi.", category="NETWORK")
        self.assertEqual(post(self.client, "/staff/knowledge", state="DRAFT", **article).status_code, 302)
        guide_id = self.query("SELECT guide_id FROM knowledge_guides")[0]["guide_id"]

        student = portal.app.test_client()
        with student.session_transaction() as state:
            state.update(user_id=1, csrf_token=token)
        self.assertEqual(student.get(f"/student/knowledge/{guide_id}").status_code, 404)
        self.assertEqual(post(self.client, "/staff/knowledge", guide_id=guide_id, state="PUBLISHED", **article).status_code, 302)
        self.assertIn(b"Reconnect to Wi-Fi", student.get(f"/student/knowledge/{guide_id}").data)
        self.assertEqual(post(self.client, staff_path, action="reply", body="Internal record", internal="1").status_code, 302)
        self.assertIn(b"0 unread", student.get("/student/updates").data)
        self.assertEqual(post(self.client, staff_path, action="reply", body="Try this guide", guide_id=guide_id).status_code, 302)
        conversation = student.get(student_path)
        self.assertIn(b"Open linked guide", conversation.data)
        self.assertNotIn(b"Internal record", conversation.data)
        self.assertIn(b"1 unread", student.get("/student/updates").data)
        update_id = self.query("SELECT notification_id FROM desk_notifications")[0]["notification_id"]
        self.assertEqual(post(student, "/student/updates", through=update_id).status_code, 302)
        self.assertIn(b"0 unread", student.get("/student/updates").data)
        self.assertEqual(post(student, student_path, action="reply", body="Done.").status_code, 302)
        self.assertIn(b"Student replied", self.client.get("/staff/updates").data)
        self.assertEqual(post(student, student_path, action="reply", internal="1", body="Forged").status_code, 400)
        self.assertEqual(student.get("/staff/reports").status_code, 403)
        self.assertIn(b"NETWORK,1,1,0,1,", self.client.get("/staff/reports?format=csv").data)
        self.assertEqual(post(self.client, f"/staff/tickets/{self.ticket_id}/status",
                              status="IN_PROGRESS").status_code, 302)
        self.assertIn(b"Ticket status changed to IN PROGRESS", student.get("/student/updates").data)
        self.assertEqual(post(self.client, "/staff/knowledge", guide_id=guide_id, state="ARCHIVED", **article).status_code, 302)
        self.assertEqual(student.get(f"/student/knowledge/{guide_id}").status_code, 404)
        self.assertNotIn(b"Open linked guide", student.get(student_path).data)
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            other_id = conn.execute(
                "INSERT INTO users(full_name, email, password_hash, role) VALUES ('Other', 'other@example.test', 'unused', 'STUDENT')"
            ).lastrowid
        with student.session_transaction() as state:
            state["user_id"] = other_id
        self.assertEqual(student.get(student_path).status_code, 404)
        self.assertIn(b"0 unread", student.get("/student/updates").data)


    def login(
        self,
        email="support@example.com",
        password="DemoPass123!"
    ):

        self.client.get("/staff/login")

        return self.client.post(
            "/staff/login",
            data={
                "email": email,
                "password": password,
                "csrf_token": self.csrf()
            },
            follow_redirects=True
        )


    def update_ticket(
        self,
        category="SOFTWARE",
        status="IN_PROGRESS",
        ticket_id=None,
        extra=None
    ):

        if ticket_id is None:

            ticket_id = self.ticket_id

        self.client.get(
            f"/staff/tickets/{self.ticket_id}"
        )

        data = {
            "corrected_category": category,
            "status": status,
            "csrf_token": self.csrf()
        }

        if extra:

            data.update(extra)

        return self.client.post(
            f"/staff/tickets/{ticket_id}/update",
            data=data,
            follow_redirects=True
        )


    def get_ticket(self):

        return self.query(
            """
            SELECT *
            FROM tickets
            WHERE ticket_id = ?
            """,
            (self.ticket_id,)
        )[0]


    def get_history(self):

        return self.query(
            """
            SELECT *
            FROM ticket_history
            WHERE ticket_id = ?
            ORDER BY history_id
            """,
            (self.ticket_id,)
        )


    # ======================================
    # TEST 01: STAFF LOGIN PAGE
    # ======================================

    def test_01_staff_login_page(self):

        response = self.client.get("/staff/login")

        self.assertEqual(response.status_code, 200)

        self.assertIn(
            b"IT Support Staff sign-in",
            response.data
        )


    # ======================================
    # TEST 02: IT SUPPORT AUTHENTICATION
    # ======================================

    def test_02_it_support_login(self):

        response = self.login()

        self.assertEqual(response.status_code, 200)

        self.assertIn(
            b"IT Support Staff Dashboard",
            response.data
        )

        self.assertIn(
            b"Demo IT Support",
            response.data
        )


    # ======================================
    # TEST 03: STAFF ROLE AUTHENTICATION
    # ======================================

    def test_03_general_staff_role_rejected(self):
        # Integration retains the IT_SUPPORT-only policy.
        response = self.login(email="staff@example.com")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.client.get('/staff/dashboard').status_code, 302)


    # ======================================
    # TEST 04: STUDENT ACCESS REJECTED
    # ======================================

    def test_04_student_login_rejected(self):

        response = self.login(
            email="student@example.com"
        )

        self.assertEqual(response.status_code, 401)

        self.assertIn(
            b"Unable to sign in with those credentials",
            response.data
        )


    # ======================================
    # TEST 05: INCORRECT PASSWORD
    # ======================================

    def test_05_invalid_password_rejected(self):

        response = self.login(
            password="incorrect-password"
        )

        self.assertEqual(response.status_code, 401)


    # ======================================
    # TEST 06: UNAUTHORISED DASHBOARD ACCESS
    # ======================================

    def test_06_unauthorised_dashboard_access(self):

        response = self.client.get(
            "/staff/dashboard"
        )

        self.assertEqual(response.status_code, 302)

        self.assertIn(
            "/staff/login",
            response.headers["Location"]
        )


    # ======================================
    # TEST 07: UNAUTHORISED TICKET UPDATE
    # ======================================

    def test_07_unauthorised_ticket_update(self):

        response = self.client.post(
            f"/staff/tickets/{self.ticket_id}/update",
            data={
                "corrected_category": "AUDIO",
                "status": "CLOSED"
            }
        )

        self.assertEqual(response.status_code, 401)

        ticket = self.get_ticket()

        self.assertEqual(ticket["status"], "OPEN")

        self.assertIsNone(
            ticket["corrected_category"]
        )

        self.assertEqual(
            len(self.get_history()),
            0
        )


    # ======================================
    # TEST 08: DASHBOARD TICKET DISPLAY
    # ======================================

    def test_08_dashboard_ticket_display(self):

        response = self.login()

        self.assertIn(
            self.original_description.encode(),
            response.data
        )

        self.assertIn(b"NETWORK", response.data)

        self.assertIn(b"OPEN", response.data)

        self.assertIn(b"Created (UTC)", response.data)

        self.assertIn(
            b"Corrected Category",
            response.data
        )


    # ======================================
    # TEST 09: TICKET DETAIL DISPLAY
    # ======================================

    def test_09_ticket_detail_display(self):

        self.login()

        response = self.client.get(
            f"/staff/tickets/{self.ticket_id}"
        )

        self.assertEqual(response.status_code, 200)

        self.assertIn(
            b"Original Ticket Information",
            response.data
        )

        self.assertIn(
            b"Ticket Audit History",
            response.data
        )

        self.assertIn(
            self.original_description.encode(),
            response.data
        )


    # ======================================
    # TEST 10: CATEGORY CORRECTION
    # ======================================

    def test_10_corrected_category_saved(self):

        self.login()

        response = self.update_ticket(
            category="SOFTWARE",
            status="OPEN"
        )

        self.assertEqual(response.status_code, 200)

        self.assertIn(
            b"Ticket updated successfully",
            response.data
        )

        ticket = self.get_ticket()

        self.assertEqual(
            ticket["corrected_category"],
            "SOFTWARE"
        )

        self.assertEqual(
            ticket["suggested_category"],
            "NETWORK"
        )


    # ======================================
    # TEST 11: ALL VALID STATUS VALUES
    # ======================================

    def test_11_all_valid_status_updates(self):

        self.login()

        statuses = [
            "IN_PROGRESS",
            "RESOLVED",
            "CLOSED",
            "OPEN"
        ]

        for status in statuses:

            with self.subTest(status=status):

                response = self.update_ticket(
                    category="NETWORK",
                    status=status
                )

                self.assertEqual(
                    response.status_code,
                    200
                )

                self.assertEqual(
                    self.get_ticket()["status"],
                    status
                )


    # ======================================
    # TEST 12: INVALID CATEGORY
    # ======================================

    def test_12_invalid_category_rejected(self):

        self.login()

        response = self.update_ticket(
            category="INVALID_CATEGORY"
        )

        self.assertEqual(response.status_code, 400)

        self.assertIn(
            b"Invalid corrected category",
            response.data
        )

        ticket = self.get_ticket()

        self.assertIsNone(
            ticket["corrected_category"]
        )

        self.assertEqual(ticket["status"], "OPEN")

        self.assertEqual(
            len(self.get_history()),
            0
        )


    # ======================================
    # TEST 13: INVALID STATUS
    # ======================================

    def test_13_invalid_status_rejected(self):

        self.login()

        response = self.update_ticket(
            status="INVALID_STATUS"
        )

        self.assertEqual(response.status_code, 400)

        self.assertIn(
            b"Invalid ticket status",
            response.data
        )

        ticket = self.get_ticket()

        self.assertEqual(ticket["status"], "OPEN")

        self.assertIsNone(
            ticket["corrected_category"]
        )

        self.assertEqual(
            len(self.get_history()),
            0
        )


    # ======================================
    # TEST 14: ORIGINAL DATA PRESERVATION
    # ======================================

    def test_14_original_data_preserved(self):

        self.login()

        original = self.get_ticket()

        response = self.update_ticket(
            category="SOFTWARE",
            status="RESOLVED"
        )

        self.assertEqual(response.status_code, 200)

        ticket = self.get_ticket()

        self.assertEqual(
            ticket["original_description"],
            self.original_description
        )

        self.assertEqual(
            ticket["suggested_category"],
            "NETWORK"
        )

        self.assertEqual(
            ticket["created_at"],
            original["created_at"]
        )

        self.assertEqual(
            ticket["user_id"],
            original["user_id"]
        )


    # ======================================
    # TEST 15: AUDIT HISTORY ACCURACY
    # ======================================

    def test_15_audit_history_accuracy(self):

        self.login()

        self.update_ticket(
            category="SOFTWARE",
            status="IN_PROGRESS"
        )

        history = self.get_history()

        self.assertEqual(len(history), 2)

        self.assertEqual(
            history[0]["field_changed"],
            "corrected_category"
        )

        self.assertIsNone(
            history[0]["old_value"]
        )

        self.assertEqual(
            history[0]["new_value"],
            "SOFTWARE"
        )

        self.assertEqual(
            history[1]["field_changed"],
            "status"
        )

        self.assertEqual(
            history[1]["old_value"],
            "OPEN"
        )

        self.assertEqual(
            history[1]["new_value"],
            "IN_PROGRESS"
        )

        for record in history:

            self.assertEqual(
                record["changed_by"],
                3
            )

            self.assertTrue(
                record["changed_at"]
            )


    # ======================================
    # TEST 16: SERVER-CONTROLLED STAFF ID
    # ======================================

    def test_16_staff_identity_cannot_be_forged(self):
        self.login()
        for field in ['changed_by', 'user_id', 'staff_user_id', 'role', 'email']:
            with self.subTest(field=field):
                response = self.update_ticket(extra={field: '1'})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.get_ticket()['status'], 'OPEN')
                self.assertIsNone(self.get_ticket()['corrected_category'])
                self.assertEqual(len(self.get_history()), 0)


    # ======================================
    # TEST 17: NO DUPLICATE AUDIT RECORDS
    # ======================================

    def test_17_unchanged_values_no_audit(self):

        self.login()

        self.update_ticket()

        before = len(self.get_history())

        response = self.update_ticket()

        self.assertEqual(response.status_code, 200)

        self.assertIn(
            b"No changes were required",
            response.data
        )

        self.assertEqual(
            len(self.get_history()),
            before
        )


    # ======================================
    # TEST 18: MISSING TICKET
    # ======================================

    def test_18_missing_ticket_returns_404(self):

        self.login()

        response = self.client.get(
            "/staff/tickets/99999"
        )

        self.assertEqual(response.status_code, 404)

        response = self.update_ticket(
            ticket_id=99999
        )

        self.assertEqual(response.status_code, 404)


    # ======================================
    # TEST 19: CSRF VALIDATION
    # ======================================

    def test_19_invalid_csrf_rejected(self):

        self.login()

        response = self.update_ticket(
            extra={
                "csrf_token": "invalid-token"
            }
        )

        self.assertEqual(response.status_code, 400)

        self.assertEqual(
            self.get_ticket()["status"],
            "OPEN"
        )

        self.assertEqual(
            len(self.get_history()),
            0
        )


    # ======================================
    # TEST 20: TRANSACTION ROLLBACK
    # ======================================

    def test_20_transaction_rollback(self):

        self.login()

        conn = sqlite3.connect(self.db_path)

        try:

            # Simulate an audit history storage failure.

            conn.executescript(
                """
                CREATE TRIGGER simulate_audit_failure
                BEFORE INSERT ON ticket_history
                BEGIN
                    SELECT RAISE(
                        ABORT,
                        'Simulated audit storage failure'
                    );
                END;
                """
            )

            conn.commit()

        finally:

            conn.close()

        response = self.update_ticket(
            category="SOFTWARE",
            status="CLOSED"
        )

        self.assertEqual(response.status_code, 503)

        self.assertIn(
            b"Unable to save ticket changes",
            response.data
        )

        ticket = self.get_ticket()

        # Both ticket changes must be rolled back.

        self.assertEqual(
            ticket["status"],
            "OPEN"
        )

        self.assertIsNone(
            ticket["corrected_category"]
        )

        self.assertEqual(
            len(self.get_history()),
            0
        )


    # ======================================
    # TEST 21: PERSISTENT DATABASE STORAGE
    # ======================================

    def test_21_persistent_ticket_updates(self):

        self.login()

        response = self.update_ticket(
            category="AUDIO",
            status="RESOLVED"
        )

        self.assertEqual(response.status_code, 200)

        # Create a new client and database connection.

        self.client = portal.app.test_client()

        self.login()

        response = self.client.get(
            f"/staff/tickets/{self.ticket_id}"
        )

        self.assertEqual(response.status_code, 200)

        ticket = self.get_ticket()

        self.assertEqual(
            ticket["corrected_category"],
            "AUDIO"
        )

        self.assertEqual(
            ticket["status"],
            "RESOLVED"
        )

        self.assertEqual(
            len(self.get_history()),
            2
        )


    # ======================================
    # TEST 22: STAFF LOGOUT
    # ======================================

    def test_22_staff_logout(self):

        self.login()

        response = self.client.post(
            "/staff/logout",
            data={
                "csrf_token": self.csrf()
            },
            follow_redirects=True
        )

        self.assertEqual(response.status_code, 200)

        response = self.client.get(
            "/staff/dashboard"
        )

        self.assertEqual(response.status_code, 302)

        self.assertIn(
            "/staff/login",
            response.headers["Location"]
        )


if __name__ == "__main__":

    unittest.main(verbosity=2)
