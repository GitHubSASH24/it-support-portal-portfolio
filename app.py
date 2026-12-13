
import json
import os
from pathlib import Path
import sqlite3

from flask import Flask, abort, g, render_template, request, redirect, session, url_for

from classifier import build_classifier

app = Flask(__name__)

DATABASE = Path(app.root_path) / "instance" / "support_portal.db"

# Legacy fixture email; runtime ticket ownership comes from the signed-in user.
DEMO_EMAIL = "student@example.com"
MAX_DESCRIPTION_LENGTH = 5000
classify = build_classifier(
    DATABASE.with_name("classifier.joblib"),
    mode=os.environ.get("PORTAL_CLASSIFIER", "keyword"),
    logger=app.logger,
)


def get_db():
    if "db" not in g:
        if not DATABASE.is_file():
            raise RuntimeError(
                "Database missing. Check instance/support_portal.db"
            )

        db = sqlite3.connect(DATABASE, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        g.db = db

    return g.db


@app.teardown_appcontext
def close_db(error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def validate_description(raw):
    if not isinstance(raw, str):
        return None, "Please describe your IT issue."

    if not raw.strip():
        return None, "Description cannot be empty."

    if len(raw) > MAX_DESCRIPTION_LENGTH:
        return None, "Maximum 5000 characters allowed."

    return raw, None


def get_guidance(category):
    guide = get_db().execute(
        """
        SELECT guide_id, title, troubleshooting_steps,
               source_reference
        FROM knowledge_guides
        WHERE category = ?
          AND NOT EXISTS (SELECT 1 FROM desk_guide_state
                          WHERE desk_guide_state.guide_id = knowledge_guides.guide_id
                            AND state != 'PUBLISHED')
        ORDER BY guide_id
        LIMIT 1
        """,
        (category,)
    ).fetchone()

    if guide:
        return {
            "guide_id": guide["guide_id"],
            "title": guide["title"],
            "steps": guide["troubleshooting_steps"],
            "source": guide["source_reference"],
            "is_general": False
        }

    return {
        "guide_id": None,
        "title": "General Troubleshooting Advice",
        "steps": (
            "Restart the affected device or application. "
            "If the issue continues, escalate to IT support."
        ),
        "source": None,
        "is_general": True
    }


from staff_access import configure_staff
from student_access import configure_students, student_required
configure_staff(app, get_db)
configure_students(app)
from staff_dashboard import dashboard
app.register_blueprint(dashboard)
from portal_feedback import configure_feedback, error_page
configure_feedback(app)
from support_desk import desk
app.register_blueprint(desk)


@app.cli.command("upgrade-desk")
def upgrade_desk():
    """Add help desk tables to an existing portal database."""
    from contextlib import closing
    import click
    if not DATABASE.is_file():
        raise click.ClickException("Run python init_db.py to create a fresh database.")
    with closing(sqlite3.connect(DATABASE)) as db:
        db.executescript("BEGIN IMMEDIATE;\n" +
                         (Path(app.root_path) / "schema.sql").read_text(encoding="utf-8") +
                         "\nCOMMIT;")
    click.echo("Help desk schema is ready.")


@app.cli.command("create-staff")
def create_staff():
    """Create an IT support user from the machine hosting the portal."""
    import re
    import click
    from werkzeug.security import generate_password_hash

    name = click.prompt("Staff name").strip()
    email = click.prompt("Staff email").strip().lower()
    password = click.prompt("Password", hide_input=True, confirmation_prompt=True)
    if not 1 <= len(name) <= 100:
        raise click.ClickException("Enter a name of up to 100 characters.")
    if len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise click.ClickException("Enter a valid email address.")
    if not 12 <= len(password) <= 128 or not password.strip():
        raise click.ClickException("Use a password of 12 to 128 characters.")
    password_hash = generate_password_hash(password)
    try:
        connection = get_db()
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute("SELECT 1 FROM users WHERE lower(email) = ?", (email,)).fetchone():
                raise click.ClickException("This email is already registered.")
            connection.execute(
                "INSERT INTO users(full_name, email, password_hash, role) VALUES (?, ?, ?, 'IT_SUPPORT')",
                (name, email, password_hash),
            )
    except (sqlite3.Error, RuntimeError) as error:
        raise click.ClickException("Could not open or write the local portal database.") from error
    click.echo("IT support account created.")


@app.get("/")
def home():
    identity = session.get('user_id')
    if type(identity) is int:
        try:
            user = get_db().execute('SELECT role FROM users WHERE user_id = ?', (identity,)).fetchone()
        except (sqlite3.Error, RuntimeError):
            return error_page('Sign-in is temporarily unavailable.', 503)
        if user and user['role'] == 'STUDENT':
            return redirect(url_for('request_form'))
        if user and user['role'] == 'IT_SUPPORT':
            return redirect(url_for('staff.tickets'))
    return render_template('sign_in_choice.html')


@app.get('/choose-account')
def choose_account():
    # A navigation choice never grants a role or changes the signed-in identity.
    destinations = {
        url_for('students.login'): 'students.login',
        url_for('staff.login'): 'staff.login',
    }
    destination = destinations.get(request.args.get('account'))
    if destination is None:
        abort(400, description='Choose a student or staff account to continue.')
    return redirect(url_for(destination))


@app.get('/requests')
@student_required
def request_form():
    return render_template('request_form.html')


@app.route("/suggestions", methods=["GET", "POST"])
@student_required
def suggestions():
    if request.method == "GET":
        return render_template(
            "support_suggestions.html",
            description="",
            category="",
            guidance=""
        )

    description, error = validate_description(
        request.form.get("description")
    )

    if error:
        return render_template(
            "request_form.html",
            error=error
        ), 400

    category = classify(description)

    try:
        guide = get_guidance(category)
    except (sqlite3.Error, RuntimeError):
        app.logger.exception("Unable to load guidance")
        return error_page("Suggestions temporarily unavailable.", 503)

    return render_template(
        "support_suggestions.html",
        description=description,
        category=category,
        guidance=guide["steps"],
        guide_id=guide["guide_id"],
        guide_title=guide["title"],
        source_reference=guide["source"],
        is_general_guidance=guide["is_general"]
    )


@app.post("/escalate")
@student_required
def escalate():
    # JSON preserves the whitespace of the original form submission.
    # The plain field also supports existing direct POST callers.
    raw = request.form.get("description")
    if "description_json" in request.form:
        try:
            raw = json.loads(request.form["description_json"])
        except ValueError:
            return error_page("Invalid issue description.", 400)

    description, error = validate_description(raw)

    if error:
        return error_page(error, 400)

    # Never trust a user_id or category sent by the browser.
    category = classify(description)

    try:
        db = get_db()

        # The authenticated account is verified against the database per request.
        user = g.student_user

        # Transaction commits before confirmation.
        with db:
            cursor = db.execute(
                """
                INSERT INTO tickets (
                    user_id,
                    original_description,
                    suggested_category,
                    status,
                    created_at
                )
                VALUES (?, ?, ?, 'OPEN', CURRENT_TIMESTAMP)
                """,
                (
                    user["user_id"],
                    description,
                    category
                )
            )

            ticket_id = cursor.lastrowid

        # Verify the saved record can be read back.
        saved = db.execute(
            """
            SELECT
                ticket_id,
                user_id,
                original_description,
                suggested_category,
                status,
                created_at
            FROM tickets
            WHERE ticket_id = ?
            """,
            (ticket_id,)
        ).fetchone()

        if saved is None:
            app.logger.error(
                "Ticket %s could not be read after commit",
                ticket_id
            )
            return error_page(
                "Ticket storage completed, but confirmation "
                "is unavailable. Contact IT support.", 500
            )

    except (sqlite3.Error, RuntimeError):
        app.logger.exception("Ticket storage failed")
        return error_page(
            "Unable to save your ticket. "
            "Please try again later.", 503
        )

    # Confirmation is returned only after successful storage.
    return render_template(
        "ticket_confirmation.html",
        ticket_id=saved["ticket_id"],
        description=saved["original_description"],
        category=saved["suggested_category"],
        status=saved["status"],
        created_at=saved["created_at"]
    ), 201


@app.get("/resolved")
@student_required
def resolved():
    return render_template("issue_resolved.html")


@app.after_request
def prevent_private_page_caching(response):
    if response.mimetype == 'text/html':
        response.headers['Cache-Control'] = 'no-store'
    return response


if __name__ == "__main__":
    app.run(debug=os.environ.get("PORTAL_DEBUG") == "1")
