"""Authentication and ownership checks using temporary synthetic accounts."""
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from werkzeug.security import generate_password_hash
import app as portal


class StudentAccessTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = Path(self.temp.name) / 'accounts.db'
        change = patch.object(portal, 'DATABASE', self.database)
        change.start()
        self.addCleanup(change.stop)
        with closing(sqlite3.connect(self.database)) as db, db:
            db.executescript((Path(portal.app.root_path) / 'schema.sql').read_text())
            for name, role in [('alice','STUDENT'),('bob','STUDENT'),('support','IT_SUPPORT'),('staff','STAFF')]:
                db.execute('INSERT INTO users(full_name,email,password_hash,role) VALUES (?,?,?,?)',
                           (name, name+'@test.local', generate_password_hash('test-password'), role))
            for identity, description in [(1,'ALICE PRIVATE ISSUE'),(2,'BOB PRIVATE ISSUE')]:
                db.execute('INSERT INTO tickets(user_id,original_description,suggested_category) VALUES (?,?,?)', (identity,description,'AUDIO'))
        self.client = portal.app.test_client()

    def token(self):
        with self.client.session_transaction() as state:
            return state['csrf_token']

    def login(self, who='alice', path='/student/login', password='test-password', extra=None):
        self.client.get(path)
        return self.client.post(path, data={'email':who+'@test.local','password':password,'csrf_token':self.token(),**(extra or {})})

    def test_two_sign_in_options(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'/student/login', response.data)
        self.assertIn(b'/staff/login', response.data)

    def test_signed_out_routes(self):
        for path in ['/requests','/suggestions','/resolved','/student/tickets','/student/tickets/1']:
            response = self.client.get(path)
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response.location.endswith('/student/login'))
        for path in ['/suggestions','/escalate']:
            self.assertEqual(self.client.post(path, data={'description':'my headset'}).status_code, 401)

    def test_login_rotates_token_and_uses_stored_identity(self):
        self.client.get('/student/login')
        old = self.token()
        self.assertEqual(self.login().status_code, 302)
        self.assertNotEqual(old, self.token())
        with self.client.session_transaction() as state:
            self.assertEqual(state['user_id'], 1)
            self.assertNotIn('role', state)
        self.assertEqual(self.client.get('/requests').status_code, 200)
        self.assertTrue(self.client.get('/').location.endswith('/requests'))

    def test_wrong_password_unknown_account_and_wrong_role(self):
        for who,password in [('alice','wrong'),('missing','test-password'),('support','test-password'),('staff','test-password')]:
            self.assertEqual(self.login(who,password=password).status_code, 401)
            with self.client.session_transaction() as state:
                self.assertNotIn('user_id', state)

    def test_login_csrf_and_role_injection(self):
        self.assertEqual(self.client.post('/student/login',data={'email':'alice@test.local','password':'test-password'}).status_code, 400)
        self.assertEqual(self.login(extra={'role':'STUDENT'}).status_code, 400)

    def test_student_cannot_access_staff(self):
        self.login()
        self.assertEqual(self.client.get('/staff/tickets').status_code, 403)
        self.assertEqual(self.client.post('/staff/tickets/1/status',data={'status':'CLOSED','csrf_token':self.token()}).status_code, 403)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT status FROM tickets WHERE ticket_id=1').fetchone()[0], 'OPEN')

    def test_staff_cannot_submit_as_student(self):
        self.assertEqual(self.login('support','/staff/login').status_code, 302)
        self.assertEqual(self.client.get('/requests').status_code, 403)
        self.assertEqual(self.client.get('/student/tickets').status_code, 403)
        self.assertEqual(self.client.post('/escalate',data={'description':'my headset','csrf_token':self.token()}).status_code, 403)

    def test_list_and_detail_only_own_tickets(self):
        self.login()
        response = self.client.get('/student/tickets')
        self.assertIn(b'ALICE PRIVATE ISSUE', response.data)
        self.assertNotIn(b'BOB PRIVATE ISSUE', response.data)
        self.assertEqual(self.client.get('/student/tickets/1').status_code, 200)
        for identity in [2,999]:
            self.assertEqual(self.client.get(f'/student/tickets/{identity}').status_code, 404)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')

    def test_empty_ticket_list(self):
        self.login('bob')
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('DELETE FROM tickets WHERE user_id=2')
        self.assertIn(b'no support tickets yet', self.client.get('/student/tickets').data)

    def test_ticket_ownership_and_description_preserved(self):
        self.login('bob')
        description = '  My headset has no sound.\r\nPlease help.  '
        response = self.client.post('/escalate',data={'description':description,'csrf_token':self.token()})
        self.assertEqual(response.status_code, 201)
        with closing(sqlite3.connect(self.database)) as db:
            row = db.execute('SELECT user_id,original_description,status FROM tickets ORDER BY ticket_id DESC LIMIT 1').fetchone()
        self.assertEqual(row, (2,description,'OPEN'))
        fresh = portal.app.test_client()
        self.assertEqual(fresh.get('/student/tickets/3').status_code, 302)

    def test_csrf_prevents_student_posts(self):
        self.login()
        for path in ['/suggestions','/escalate']:
            for token in ['', 'forged']:
                self.assertEqual(self.client.post(path,data={'description':'my headset','csrf_token':token}).status_code, 400)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM tickets').fetchone()[0], 2)

    def test_forged_identity_and_category_rejected(self):
        self.login()
        for field in ['user_id','role','category','changed_by']:
            response = self.client.post('/escalate',data={'description':'my headset','csrf_token':self.token(),field:'2'})
            self.assertEqual(response.status_code, 400)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM tickets').fetchone()[0], 2)

    def test_role_and_deleted_user_rechecked(self):
        self.login()
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE users SET role='STAFF' WHERE user_id=1")
        with self.client.session_transaction() as state:
            state['role'] = 'STUDENT'
        self.assertEqual(self.client.get('/student/tickets').status_code, 403)
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('DELETE FROM users WHERE user_id=1')
        self.assertEqual(self.client.get('/requests').status_code, 403)

    def test_logout_and_reentry(self):
        self.login()
        self.assertEqual(self.client.post('/student/logout',data={'csrf_token':'bad'}).status_code, 400)
        self.assertEqual(self.client.post('/student/logout',data={'csrf_token':self.token()}).status_code, 302)
        with self.client.session_transaction() as state:
            self.assertEqual(dict(state), {})
        self.assertEqual(self.client.get('/student/tickets').status_code, 302)
        self.assertEqual(self.client.post('/escalate',data={'description':'my headset'}).status_code, 401)

    def test_staff_update_visible_to_owner(self):
        self.login('support','/staff/login')
        self.assertEqual(self.client.post('/staff/tickets/1/status',data={'status':'IN_PROGRESS','csrf_token':self.token()}).status_code, 302)
        self.login('alice')
        response = self.client.get('/student/tickets/1')
        for value in [b'IN_PROGRESS',b'ALICE PRIVATE ISSUE',b'Ticket updates',b'OPEN']:
            self.assertIn(value, response.data)
        self.assertEqual(self.client.post('/student/tickets/1',data={'status':'CLOSED','csrf_token':self.token()}).status_code, 405)
