"""Receipt privacy and feedback checked against actual database effects."""
from contextlib import closing
import sqlite3
from unittest import TestCase
from unittest.mock import patch
import test_student_access as fixtures
import app as portal


class ReceiptFeedbackTests(TestCase):
    setUp = fixtures.StudentAccessTests.setUp
    login = fixtures.StudentAccessTests.login
    token = fixtures.StudentAccessTests.token

    def update(self, status='IN_PROGRESS', **extra):
        return self.client.post('/staff/tickets/1/status', data={
            'status': status, 'csrf_token': self.token(), **extra,
        })

    def test_owner_receipt_uses_saved_record_and_print_controls(self):
        self.login()
        response = self.client.get('/student/tickets/1/receipt')
        self.assertEqual(response.status_code, 200)
        for value in [b'Support Ticket Receipt', b'Ticket #1', b'ALICE PRIVATE ISSUE',
                      b'OPEN', b'AUDIO', b'Print / Save as PDF', b'UTC']:
            self.assertIn(value, response.data)
        self.assertNotIn(b'BOB PRIVATE ISSUE', response.data)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')

    def test_receipt_access_boundaries(self):
        self.assertEqual(self.client.get('/student/tickets/1/receipt').status_code, 302)
        self.login('bob')
        for identity in [1, 999]:
            response = self.client.get(f'/student/tickets/{identity}/receipt')
            self.assertEqual(response.status_code, 404)
            self.assertNotIn(b'ALICE PRIVATE ISSUE', response.data)
        self.login('support', '/staff/login')
        self.assertEqual(self.client.get('/student/tickets/1/receipt').status_code, 403)

    def test_receipt_is_read_only_and_escapes_description(self):
        description = '<script>alert("x")</script>\n  Preserve whitespace.'
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('UPDATE tickets SET original_description=? WHERE ticket_id=1', (description,))
        self.login()
        response = self.client.get('/student/tickets/1/receipt')
        self.assertIn(b'&lt;script&gt;', response.data)
        self.assertNotIn(b'<script>alert(', response.data)
        self.assertIn(b'\n  Preserve whitespace.', response.data)
        self.assertEqual(self.client.post('/student/tickets/1/receipt', data={}).status_code, 405)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT original_description FROM tickets WHERE ticket_id=1').fetchone()[0], description)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM ticket_history').fetchone()[0], 0)

    def test_receipt_links_on_confirmation_and_ticket_detail(self):
        self.login()
        detail = self.client.get('/student/tickets/1')
        self.assertIn(b'/student/tickets/1/receipt', detail.data)
        confirmation = self.client.post('/escalate', data={
            'description': 'My Wi-Fi keeps disconnecting.', 'csrf_token': self.token(),
        })
        self.assertEqual(confirmation.status_code, 201)
        self.assertIn(b'/student/tickets/3/receipt', confirmation.data)

    def test_success_notification_after_commit_and_only_once(self):
        self.login('support', '/staff/login')
        response = self.update()
        self.assertEqual(response.status_code, 302)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT status FROM tickets WHERE ticket_id=1').fetchone()[0], 'IN_PROGRESS')
            self.assertEqual(db.execute('SELECT COUNT(*) FROM ticket_history').fetchone()[0], 1)
        page = self.client.get(response.location)
        self.assertIn(b'Ticket 1 status updated to IN_PROGRESS.', page.data)
        self.assertIn(b'notice-success', page.data)
        self.assertNotIn(b'Ticket 1 status updated to IN_PROGRESS.', self.client.get(response.location).data)

    def test_no_change_notification_does_not_add_history(self):
        self.login('support', '/staff/login')
        response = self.update('OPEN')
        page = self.client.get(response.location)
        self.assertIn(b'Ticket 1 already has status OPEN.', page.data)
        self.assertIn(b'notice-info', page.data)
        self.assertNotIn(b'notice-success', page.data)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM ticket_history').fetchone()[0], 0)

    def test_failed_transaction_shows_error_without_success(self):
        self.login('support', '/staff/login')
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("CREATE TRIGGER fail_history BEFORE INSERT ON ticket_history BEGIN SELECT RAISE(ABORT,'private database error'); END")
        with self.assertLogs(portal.app.logger, 'ERROR'):
            response = self.update()
        self.assertEqual(response.status_code, 503)
        self.assertIn(b'No changes were saved.', response.data)
        self.assertIn(b'role="alert"', response.data)
        self.assertNotIn(b'private database error', response.data)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT status FROM tickets WHERE ticket_id=1').fetchone()[0], 'OPEN')
            self.assertEqual(db.execute('SELECT COUNT(*) FROM ticket_history').fetchone()[0], 0)
        self.assertNotIn(b'notice-success', self.client.get('/staff/tickets').data)

    def test_rejections_retain_status_and_do_not_change_ticket(self):
        self.login('support', '/staff/login')
        response = self.update(csrf_token='wrong')
        self.assertEqual(response.status_code, 400)
        self.assertIn(b'Invalid or missing form token.', response.data)
        self.assertIn(b'notice-error', response.data)
        response = self.update('INVALID')
        self.assertEqual(response.status_code, 400)
        self.assertIn(b'Invalid ticket status.', response.data)
        self.login('alice')
        response = self.update()
        self.assertEqual(response.status_code, 403)
        self.assertIn(b'You do not have permission', response.data)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT status FROM tickets WHERE ticket_id=1').fetchone()[0], 'OPEN')

    def test_receipt_reflects_current_status_and_corrected_category(self):
        self.login('support', '/staff/login')
        self.update('RESOLVED')
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE tickets SET corrected_category='SOFTWARE' WHERE ticket_id=1")
        self.login('alice')
        page = self.client.get('/student/tickets/1/receipt')
        for value in [b'RESOLVED', b'AUDIO', b'SOFTWARE', b'ALICE PRIVATE ISSUE']:
            self.assertIn(value, page.data)

    def test_database_unavailable_has_actionable_feedback(self):
        self.login('support', '/staff/login')
        original = portal.app.extensions['staff_get_db']
        calls = 0

        def unavailable_after_role_check():
            nonlocal calls
            calls += 1
            if calls == 1:
                return original()
            raise RuntimeError('private connection details')

        with patch.dict(portal.app.extensions, {'staff_get_db': unavailable_after_role_check}):
            with self.assertLogs(portal.app.logger, 'ERROR'):
                response = self.update()
        self.assertEqual(response.status_code, 503)
        self.assertIn(b'Unable to update the ticket.', response.data)
        self.assertNotIn(b'private connection details', response.data)
