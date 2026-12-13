"""Isolated staff boundary tests: temporary synthetic records only."""
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from werkzeug.security import generate_password_hash
import app as portal


class StaffAccessTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = Path(self.temp.name) / 'test.db'
        self.patch = patch.object(portal, 'DATABASE', self.database)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        with closing(sqlite3.connect(self.database)) as db, db:
            db.executescript((Path(portal.app.root_path) / 'schema.sql').read_text())
            for role in ['STUDENT', 'STAFF', 'IT_SUPPORT']:
                db.execute('INSERT INTO users (full_name,email,password_hash,role) VALUES (?,?,?,?)',
                           (role, role+'@test.local', generate_password_hash('test-password'), role))
            db.execute("INSERT INTO tickets (user_id,original_description,suggested_category) VALUES (1,'Original issue','AUDIO')")
        self.client = portal.app.test_client()

    def state(self):
        with closing(sqlite3.connect(self.database)) as db:
            return (db.execute('SELECT * FROM tickets').fetchall(), db.execute('SELECT * FROM ticket_history').fetchall())

    def login(self, role='IT_SUPPORT', password='test-password', extra=None):
        self.client.get('/staff/login')
        with self.client.session_transaction() as session:
            self.token = session['csrf_token']
        response = self.client.post('/staff/login', data=dict(email=role+'@test.local',password=password,csrf_token=self.token,**(extra or {})))
        with self.client.session_transaction() as session:
            self.token = session['csrf_token']
        return response

    def update(self, **fields):
        return self.client.post('/staff/tickets/1/status', data={'status':'RESOLVED','csrf_token':self.token,**fields})

    def test_valid_hash_login_and_session(self):
        self.assertEqual(self.login().status_code,302)
        with self.client.session_transaction() as session:
            self.assertEqual(session['user_id'],3)
            self.assertNotIn('role',session)
        self.assertEqual(self.client.get('/staff/tickets').status_code,200)

    def test_bad_password_and_non_support_login(self):
        for role,password in [('IT_SUPPORT','wrong'),('STUDENT','test-password'),('STAFF','test-password')]:
            self.assertEqual(self.login(role,password).status_code,401)
            with self.client.session_transaction() as session:
                self.assertNotIn('user_id',session)

    def test_signed_out_routes_do_not_mutate(self):
        before=self.state()
        self.assertEqual(self.client.get('/staff/tickets').status_code,302)
        self.assertEqual(self.client.post('/staff/tickets/1/status',data={'status':'RESOLVED'}).status_code,401)
        self.assertEqual(self.state(),before)

    def test_server_role_checked_each_request(self):
        self.login()
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE users SET role='STAFF' WHERE user_id=3")
        before=self.state()
        self.assertEqual(self.client.get('/staff/tickets').status_code,403)
        self.assertEqual(self.update().status_code,403)
        self.assertEqual(self.state(),before)

    def test_forged_session_role_does_not_grant_access(self):
        with self.client.session_transaction() as session:
            session['user_id']=1
            session['role']='IT_SUPPORT'
        self.assertEqual(self.client.get('/staff/tickets').status_code,403)

    def test_browser_identity_fields_rejected(self):
        self.login()
        before=self.state()
        for field in ['user_id','role','changed_by','staff_id','email']:
            self.assertEqual(self.update(**{field:'3'}).status_code,400)
        self.assertEqual(self.state(),before)

    def test_login_role_injection_rejected(self):
        self.assertEqual(self.login(extra={'role':'IT_SUPPORT'}).status_code,400)

    def test_missing_invalid_csrf_and_invalid_status(self):
        self.login()
        before=self.state()
        for token in ['', 'forged']:
            self.assertEqual(self.update(csrf_token=token).status_code,400)
        self.assertEqual(self.update(status='INVALID').status_code,400)
        self.assertEqual(self.state(),before)

    def test_login_requires_csrf(self):
        self.assertEqual(self.client.post('/staff/login',data={'email':'IT_SUPPORT@test.local','password':'test-password'}).status_code,400)

    def test_status_update_records_server_identity(self):
        self.login()
        self.assertEqual(self.update().status_code,302)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT status, original_description FROM tickets').fetchone(),('RESOLVED','Original issue'))
            self.assertEqual(db.execute('SELECT changed_by,field_changed,old_value,new_value FROM ticket_history').fetchone(),(3,'status','OPEN','RESOLVED'))

    def test_history_failure_rolls_back_ticket(self):
        self.login()
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("CREATE TRIGGER fail_history BEFORE INSERT ON ticket_history BEGIN SELECT RAISE(ABORT,'synthetic failure'); END")
        before=self.state()
        with self.assertLogs(portal.app.logger,'ERROR'):
            self.assertEqual(self.update().status_code,503)
        self.assertEqual(self.state(),before)

    def test_logout_clears_session_and_blocks_update(self):
        self.login()
        self.assertEqual(self.client.post('/staff/logout',data={'csrf_token':'wrong'}).status_code,400)
        self.assertEqual(self.client.post('/staff/logout',data={'csrf_token':self.token}).status_code,302)
        with self.client.session_transaction() as session:
            self.assertEqual(dict(session),{})
        before=self.state()
        self.assertEqual(self.update().status_code,401)
        self.assertEqual(self.state(),before)
