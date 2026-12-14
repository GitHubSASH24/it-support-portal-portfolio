"""Staff access boundary and minimal ticket-update integration routes."""
import functools
import hmac
import secrets
import sqlite3
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash
from portal_feedback import error_page

staff = Blueprint('staff', __name__, url_prefix='/staff')


def configure_staff(app, get_db):
    # Persistent local key: create once, never commit or distribute it.
    key_path = Path(app.instance_path) / 'session-secret.key'
    key_path.parent.mkdir(parents=True, exist_ok=True)
    import os
    configured = os.environ.get('PORTAL_SECRET_KEY')
    if not configured:
        try:
            with key_path.open('x', encoding='ascii') as file:
                file.write(secrets.token_hex(32))
            key_path.chmod(0o600)
        except FileExistsError:
            pass
        configured = key_path.read_text(encoding='ascii').strip()
    if len(configured) < 32:
        raise RuntimeError('PORTAL_SECRET_KEY must contain at least 32 characters')
    app.config.update(SECRET_KEY=configured, SESSION_COOKIE_HTTPONLY=True,
                      SESSION_COOKIE_SAMESITE='Lax',
                      SESSION_COOKIE_SECURE=os.environ.get('PORTAL_HTTPS') == '1')
    app.extensions['staff_get_db'] = get_db
    app.register_blueprint(staff)


def db():
    return current_app.extensions['staff_get_db']()


def csrf_token():
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_urlsafe(32)
    return session['csrf_token']


@staff.app_context_processor
def template_helpers():
    return {'csrf_token': csrf_token}


def validate_post():
    token = request.form.get('csrf_token', '')
    expected = session.get('csrf_token', '')
    if not expected or not hmac.compare_digest(token.encode(), expected.encode()):
        abort(400, 'Invalid or missing form token. Reload the page and try again.')
    # Identity/role always comes from the signed session plus the database.
    if set(request.form) & {'user_id', 'role', 'changed_by', 'staff_id', 'email'}:
        abort(400, 'Identity and role fields are not accepted for this action.')


def support_required(view):
    @functools.wraps(view)
    def protected(*args, **kwargs):
        identity = session.get('user_id')
        if type(identity) is not int:
            if request.method == 'GET':
                return redirect(url_for('staff.login'))
            abort(401)
        try:
            user = db().execute('SELECT user_id, full_name, role FROM users WHERE user_id = ?', (identity,)).fetchone()
        except (sqlite3.Error, RuntimeError):
            abort(503)
        if user is None or user['role'] != 'IT_SUPPORT':
            abort(403)
        g.staff_user = user
        if request.method == 'POST':
            validate_post()
        return view(*args, **kwargs)
    return protected


@staff.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        supplied = request.form.get('csrf_token', '')
        expected = session.get('csrf_token', '')
        if not expected or not hmac.compare_digest(supplied.encode(), expected.encode()):
            abort(400, 'Invalid or missing form token. Reload the page and try again.')
        if set(request.form) - {'email', 'password', 'csrf_token'}:
            abort(400, 'Unexpected sign-in fields.')
        try:
            user = db().execute('SELECT user_id, password_hash, role FROM users WHERE email = ?', (request.form.get('email', '').strip(),)).fetchone()
            valid = user is not None and check_password_hash(user['password_hash'], request.form.get('password', ''))
        except (sqlite3.Error, RuntimeError):
            return render_template('staff_login.html', error='Sign-in is temporarily unavailable.'), 503
        if valid and user['role'] == 'IT_SUPPORT':
            session.clear()
            session['user_id'] = user['user_id']
            csrf_token()
            return redirect(url_for('staff.tickets'))
        error = 'Unable to sign in with those credentials.'
    return render_template('staff_login.html', error=error), 401 if error else 200


@staff.get('/tickets')
@support_required
def tickets():
    from staff_dashboard import render_overview
    return render_overview()


@staff.post('/tickets/<int:ticket_id>/status')
@support_required
def update_status(ticket_id):
    if set(request.form) - {'csrf_token', 'status'}:
        abort(400, 'Unexpected ticket-update fields.')
    status = request.form.get('status')
    if status not in {'OPEN', 'IN_PROGRESS', 'WAITING_ON_STUDENT', 'RESOLVED', 'CLOSED'}:
        abort(400, 'Invalid ticket status.')
    try:
        connection = db()
    except (sqlite3.Error, RuntimeError):
        current_app.logger.exception("Unable to open ticket database")
        return error_page("Unable to update the ticket. Please try again later.", 503)
    try:
        # Reserve the writer before reading the old value for accurate history.
        connection.execute('BEGIN IMMEDIATE')
        ticket = connection.execute('SELECT status FROM tickets WHERE ticket_id = ?', (ticket_id,)).fetchone()
        if ticket is None:
            connection.rollback()
            abort(404)
        changed = ticket['status'] != status
        if changed:
            connection.execute('UPDATE tickets SET status = ? WHERE ticket_id = ?', (status, ticket_id))
            connection.execute('INSERT INTO ticket_history (ticket_id, changed_by, field_changed, old_value, new_value) VALUES (?, ?, ?, ?, ?)',
                               (ticket_id, g.staff_user['user_id'], 'status', ticket['status'], status))
        connection.commit()
    except sqlite3.Error:
        connection.rollback()
        current_app.logger.exception('Staff ticket update failed')
        return error_page('Unable to update the ticket. No changes were saved. Please try again later.', 503)
    if changed:
        flash(f'Ticket {ticket_id} status updated to {status}.', 'success')
    else:
        flash(f'Ticket {ticket_id} already has status {status}.', 'info')
    return redirect(url_for('staff.tickets'))


@staff.post('/logout')
@support_required
def logout():
    session.clear()
    return redirect(url_for('staff.login'))
