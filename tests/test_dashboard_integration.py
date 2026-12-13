"""Task 4.2 dashboard joined to Task 4.3 student ownership and receipts."""
from contextlib import closing
import sqlite3
from unittest import TestCase
import test_student_access as fixtures
import app as portal


class DashboardIntegrationTests(TestCase):
    setUp = fixtures.StudentAccessTests.setUp
    login = fixtures.StudentAccessTests.login
    token = fixtures.StudentAccessTests.token

    def update(self, category='NETWORK', status='IN_PROGRESS', **extra):
        return self.client.post('/staff/tickets/1/update', data={
            'corrected_category': category, 'status': status,
            'csrf_token': self.token(), **extra,
        })

    def test_correction_visible_to_owner_and_receipt_but_not_other_student(self):
        self.login('support', '/staff/login')
        self.assertEqual(self.update().status_code, 302)
        self.login('alice')
        for path in ['/student/tickets', '/student/tickets/1', '/student/tickets/1/receipt']:
            response = self.client.get(path)
            for value in [b'ALICE PRIVATE ISSUE', b'NETWORK', b'IN_PROGRESS']:
                self.assertIn(value, response.data)
        detail = self.client.get('/student/tickets/1')
        self.assertIn(b'AUDIO', detail.data)
        self.assertIn(b'corrected category', detail.data)
        self.login('bob')
        for path in ['/student/tickets/1', '/student/tickets/1/receipt']:
            response = self.client.get(path)
            self.assertEqual(response.status_code, 404)
            self.assertNotIn(b'ALICE PRIVATE ISSUE', response.data)

    def test_new_routes_reuse_role_and_csrf_guards(self):
        before = None
        with closing(sqlite3.connect(self.database)) as db:
            before = db.execute('SELECT * FROM tickets').fetchall()
        self.assertEqual(self.client.get('/staff/tickets/1').status_code, 302)
        self.assertEqual(self.client.post('/staff/tickets/1/update', data={}).status_code, 401)
        self.login()
        for path in ['/staff/dashboard', '/staff/tickets/1']:
            self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.update().status_code, 403)
        self.login('support', '/staff/login')
        self.assertEqual(self.update(csrf_token='wrong').status_code, 400)
        for fields in [{'role': 'IT_SUPPORT'}, {'original_description': 'replace'}, {'suggested_category': 'ACCOUNT'}]:
            self.assertEqual(self.update(**fields).status_code, 400)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT * FROM tickets').fetchall(), before)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM ticket_history').fetchone()[0], 0)

    def test_clear_correction_restores_original_effective_category(self):
        self.login('support', '/staff/login')
        self.update('SOFTWARE')
        self.assertEqual(self.update('', 'RESOLVED').status_code, 302)
        with closing(sqlite3.connect(self.database)) as db:
            row = db.execute('SELECT suggested_category,corrected_category,status FROM tickets WHERE ticket_id=1').fetchone()
            self.assertEqual(row, ('AUDIO', None, 'RESOLVED'))
            history = db.execute("SELECT old_value,new_value,changed_by FROM ticket_history WHERE ticket_id=1 AND field_changed='corrected_category' ORDER BY history_id").fetchall()
            self.assertEqual(history, [(None,'SOFTWARE',3),('SOFTWARE',None,3)])
        self.login('alice')
        page = self.client.get('/student/tickets/1/receipt')
        self.assertIn(b'AUDIO', page.data)
        self.assertNotIn(b'Staff-corrected category', page.data)

    def test_dashboard_aliases_history_and_escaping(self):
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE tickets SET original_description=? WHERE ticket_id=1", ('<script>private</script>',))
        self.login('support', '/staff/login')
        self.update()
        for path in ['/staff/tickets', '/staff/dashboard', '/staff/tickets/1']:
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn(b'&lt;script&gt;private&lt;/script&gt;', response.data)
            self.assertNotIn(b'<script>private</script>', response.data)
            self.assertEqual(response.headers['Cache-Control'], 'no-store')
        detail = self.client.get('/staff/tickets/1')
        self.assertIn(b'Ticket Audit History', detail.data)
        self.assertIn(b'support', detail.data)
        self.assertIn(b'IN_PROGRESS', detail.data)

    def test_general_staff_and_revoked_support_denied_on_new_routes(self):
        self.assertEqual(self.login('staff','/staff/login').status_code, 401)
        self.login('support','/staff/login')
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE users SET role='STAFF' WHERE user_id=3")
        for path in ['/staff/dashboard', '/staff/tickets/1']:
            self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.update().status_code, 403)
