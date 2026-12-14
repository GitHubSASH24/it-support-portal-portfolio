"""Student sign-in and ticket ownership, sharing the staff session configuration."""
import functools
import hmac
import re
import sqlite3
from flask import Blueprint, abort, current_app, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from portal_feedback import error_page
from staff_access import csrf_token, db, validate_post
from classifier import CATEGORIES

students = Blueprint('students', __name__, url_prefix='/student')


def configure_students(app):
    app.register_blueprint(students)


def student_required(view):
    @functools.wraps(view)
    def protected(*args, **kwargs):
        identity = session.get('user_id')
        if type(identity) is not int:
            if request.method == 'GET':
                return redirect(url_for('students.login'))
            abort(401)
        try:
            user = db().execute(
                'SELECT user_id, full_name, role FROM users WHERE user_id = ?',
                (identity,),
            ).fetchone()
        except (sqlite3.Error, RuntimeError):
            current_app.logger.exception('Unable to verify student access')
            if request.endpoint == 'suggestions':
                return error_page('Suggestions temporarily unavailable.', 503)
            return error_page('Student portal is temporarily unavailable.', 503)
        if user is None or user['role'] != 'STUDENT':
            abort(403)
        g.student_user = user
        if request.method == 'POST':
            validate_post()
            allowed = {
                'suggestions': {'description', 'csrf_token'},
                'escalate': {'description', 'description_json', 'csrf_token'},
            }.get(request.endpoint)
            if allowed is not None and set(request.form) - allowed:
                abort(400, 'Unexpected request fields.')
        return view(*args, **kwargs)
    return protected


@students.route('/login', methods=['GET', 'POST'])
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
            user = db().execute(
                'SELECT user_id, password_hash, role FROM users WHERE email = ?',
                (request.form.get('email', '').strip(),),
            ).fetchone()
            valid = user is not None and check_password_hash(
                user['password_hash'], request.form.get('password', '')
            )
        except (sqlite3.Error, RuntimeError):
            return render_template('student_login.html', error='Sign-in is temporarily unavailable.'), 503
        if valid and user['role'] == 'STUDENT':
            session.clear()
            session['user_id'] = user['user_id']
            csrf_token()
            return redirect(url_for('request_form'))
        error = 'Unable to sign in with those credentials.'
    return render_template('student_login.html', error=error), 401 if error else 200


@students.route('/register', methods=['GET', 'POST'])
def register():
    if session.get('user_id') is not None:
        return redirect(url_for('home'))
    if request.method == 'GET':
        return render_template('student_register.html')
    validate_post()
    if set(request.form) - {'csrf_token', 'full_name', 'registration_email', 'password', 'confirm_password'}:
        abort(400, 'Unexpected registration fields.')
    name = request.form.get('full_name', '').strip()
    email = request.form.get('registration_email', '').strip().lower()
    password = request.form.get('password', '')
    error = None
    if not 1 <= len(name) <= 100:
        error = 'Enter a name of up to 100 characters.'
    elif len(email) > 254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
        error = 'Enter a valid email address.'
    elif not 12 <= len(password) <= 128 or not password.strip():
        error = 'Choose a password of 12 to 128 characters.'
    elif password != request.form.get('confirm_password'):
        error = 'The passwords do not match.'
    if error:
        return render_template('student_register.html', error=error), 400
    try:
        password_hash = generate_password_hash(password)
        connection = db()
        with connection:
            connection.execute('BEGIN IMMEDIATE')
            if connection.execute('SELECT 1 FROM users WHERE lower(email) = ?', (email,)).fetchone():
                return render_template('student_register.html', error='An account could not be created with this email.'), 409
            connection.execute("""
                INSERT INTO users(full_name, email, password_hash, role)
                VALUES (?, ?, ?, 'STUDENT')
            """, (name, email, password_hash))
    except (sqlite3.Error, RuntimeError):
        current_app.logger.exception('Student account creation failed')
        return error_page('Account creation is temporarily unavailable.', 503)
    return redirect(url_for('students.login', registered=1))


@students.get('/knowledge')
@student_required
def knowledge():
    query = request.args.get('q', '').strip()[:200]
    category = request.args.get('category', '')
    if category and category not in CATEGORIES:
        abort(400, 'Invalid guide category.')
    try:
        guides = db().execute(
            """
            SELECT guide_id, category, title FROM knowledge_guides
            WHERE (? = '' OR category = ?)
              AND NOT EXISTS (SELECT 1 FROM desk_guide_state
                              WHERE desk_guide_state.guide_id = knowledge_guides.guide_id
                                AND state != 'PUBLISHED')
              AND (? = '' OR instr(lower(title), lower(?)) > 0
                          OR instr(lower(troubleshooting_steps), lower(?)) > 0)
            ORDER BY category, title, guide_id
            """,
            (category, category, query, query, query),
        ).fetchall()
    except (sqlite3.Error, RuntimeError):
        current_app.logger.exception('Unable to list knowledge guides')
        return error_page('Knowledge guides are temporarily unavailable.', 503)
    return render_template('knowledge.html', guides=guides, query=query,
                           category=category, categories=CATEGORIES)


@students.get('/knowledge/<int:guide_id>')
@student_required
def guide(guide_id):
    try:
        row = db().execute(
            """SELECT category, title, troubleshooting_steps FROM knowledge_guides
               WHERE guide_id = ? AND NOT EXISTS (
                   SELECT 1 FROM desk_guide_state
                   WHERE desk_guide_state.guide_id = knowledge_guides.guide_id AND state != 'PUBLISHED')""",
            (guide_id,),
        ).fetchone()
    except (sqlite3.Error, RuntimeError):
        current_app.logger.exception('Unable to load knowledge guide')
        return error_page('Knowledge guides are temporarily unavailable.', 503)
    if row is None:
        abort(404)
    return render_template('knowledge_guide.html', guide=row)


@students.get('/tickets')
@student_required
def tickets():
    rows = db().execute(
        'SELECT * FROM tickets WHERE user_id = ? ORDER BY ticket_id DESC',
        (g.student_user['user_id'],),
    ).fetchall()
    return render_template('student_tickets.html', tickets=rows)


@students.get('/tickets/<int:ticket_id>')
@student_required
def ticket_detail(ticket_id):
    ticket = db().execute(
        'SELECT * FROM tickets WHERE ticket_id = ? AND user_id = ?',
        (ticket_id, g.student_user['user_id']),
    ).fetchone()
    if ticket is None:
        abort(404)
    history = db().execute(
        """
        SELECT field_changed, old_value, new_value, changed_at,
               CASE WHEN changed_by = ? THEN 'You' ELSE 'IT support' END AS actor_label
        FROM ticket_history WHERE ticket_id = ? ORDER BY history_id
        """,
        (g.student_user['user_id'], ticket_id),
    ).fetchall()
    return render_template('student_ticket_detail.html', ticket=ticket, history=history)


@students.get('/tickets/<int:ticket_id>/receipt')
@student_required
def ticket_receipt(ticket_id):
    # The receipt uses the same server-side ownership boundary as ticket detail.
    ticket = db().execute(
        'SELECT * FROM tickets WHERE ticket_id = ? AND user_id = ?',
        (ticket_id, g.student_user['user_id']),
    ).fetchone()
    if ticket is None:
        abort(404)
    return render_template('ticket_receipt.html', ticket=ticket)


@students.post('/logout')
def logout():
    # Logout remains possible even if an account has been removed or its role changed.
    validate_post()
    session.clear()
    return redirect(url_for('home'))
