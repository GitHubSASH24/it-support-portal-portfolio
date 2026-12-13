"""Authenticated clients for existing business-flow tests; login is tested separately."""
from contextlib import closing
import sqlite3


def student_client(portal):
    with closing(sqlite3.connect(portal.DATABASE)) as db, db:
        user = db.execute("SELECT user_id FROM users WHERE role='STUDENT' ORDER BY user_id LIMIT 1").fetchone()
        if user is None:
            identity = db.execute("INSERT INTO users(full_name,email,password_hash,role) VALUES ('Fixture student','fixture@test.local','unused','STUDENT')").lastrowid
        else:
            identity = user[0]
    client = portal.app.test_client()
    with client.session_transaction() as state:
        state['user_id'] = identity
        state['csrf_token'] = 'business-flow-fixture-token'
    original_post = client.post
    def authenticated_post(*args, **kwargs):
        data = dict(kwargs.pop('data', {}))
        data.setdefault('csrf_token', 'business-flow-fixture-token')
        return original_post(*args, data=data, **kwargs)
    client.post = authenticated_post
    return client
