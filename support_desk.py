"""Ticket conversations, routing, notifications, article editing and reporting."""
import csv
from io import StringIO

from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, url_for

from classifier import CATEGORIES
from staff_access import db, support_required
from student_access import student_required

desk = Blueprint("desk", __name__)
PRIORITIES = ("LOW", "NORMAL", "HIGH", "URGENT")
ARTICLE_STATES = ("DRAFT", "PUBLISHED", "ARCHIVED")


def published_guides(connection):
    return connection.execute("""
        SELECT k.guide_id, k.title FROM knowledge_guides k
        LEFT JOIN desk_guide_state s USING (guide_id)
        WHERE COALESCE(s.state, 'PUBLISHED') = 'PUBLISHED'
        ORDER BY k.title, k.guide_id
    """).fetchall()


def conversation(ticket_id, user, is_staff):
    connection = db()
    ticket = connection.execute("""
        SELECT t.*, r.assignee, COALESCE(r.priority, 'NORMAL') AS priority
        FROM tickets t LEFT JOIN desk_routing r USING (ticket_id)
        WHERE t.ticket_id = ? AND (? OR t.user_id = ?)
    """, (ticket_id, is_staff, user["user_id"])).fetchone()
    if ticket is None:
        abort(404)
    endpoint = "desk.staff_conversation" if is_staff else "desk.student_conversation"
    if request.method == "POST":
        action = request.form.get("action")
        if action == "route" and is_staff:
            update_routing(connection, ticket, user["user_id"])
            flash("Assignment and priority saved.", "success")
        elif action == "reply":
            add_reply(connection, ticket, user["user_id"], is_staff)
            flash("Reply saved.", "success")
        elif action == "reopen" and not is_staff:
            add_reply(connection, ticket, user["user_id"], False, reopen=True)
            flash("Ticket reopened.", "success")
        else:
            abort(400, "Invalid ticket action.")
        return redirect(url_for(endpoint, ticket_id=ticket_id))

    replies = connection.execute("""
        SELECT m.body, m.internal, m.created_at, u.full_name,
               CASE WHEN COALESCE(s.state, 'PUBLISHED') = 'PUBLISHED'
                    THEN k.guide_id END AS guide_id
        FROM desk_replies m JOIN users u ON u.user_id = m.author
        LEFT JOIN knowledge_guides k ON k.guide_id = m.guide_id
        LEFT JOIN desk_guide_state s ON s.guide_id = k.guide_id
        WHERE m.ticket_id = ? AND (? OR m.internal = 0)
        ORDER BY m.reply_id
    """, (ticket_id, is_staff)).fetchall()
    staff = history = guides = []
    if is_staff:
        staff = connection.execute(
            "SELECT user_id, full_name FROM users WHERE role = 'IT_SUPPORT' ORDER BY full_name, user_id"
        ).fetchall()
        history = connection.execute("""
            SELECT h.*, u.full_name AS actor_name, a.full_name AS old_name, b.full_name AS new_name
            FROM desk_routing_history h JOIN users u ON u.user_id = h.actor
            LEFT JOIN users a ON a.user_id = h.old_assignee
            LEFT JOIN users b ON b.user_id = h.new_assignee
            WHERE ticket_id = ? ORDER BY event_id DESC
        """, (ticket_id,)).fetchall()
        guides = published_guides(connection)
    return render_template("desk_conversation.html", ticket=ticket, replies=replies,
                           is_staff=is_staff, staff=staff, history=history,
                           guides=guides, priorities=PRIORITIES, actor=user)


def update_routing(connection, ticket, actor):
    raw = request.form.get("assignee", "")
    priority = request.form.get("priority")
    if priority not in PRIORITIES:
        abort(400, "Invalid priority.")
    assignee = actor if raw == "me" else request.form.get("assignee", type=int)
    with connection:
        if raw and (assignee is None or not connection.execute(
            "SELECT 1 FROM users WHERE user_id = ? AND role = 'IT_SUPPORT'", (assignee,)
        ).fetchone()):
            abort(400, "Choose an IT support assignee.")
        # Acquire the write lock before reading audit values.
        connection.execute("INSERT OR IGNORE INTO desk_routing VALUES (?, NULL, 'NORMAL')",
                           (ticket["ticket_id"],))
        old = connection.execute("SELECT * FROM desk_routing WHERE ticket_id = ?",
                                 (ticket["ticket_id"],)).fetchone()
        if (old["assignee"], old["priority"]) != (assignee, priority):
            connection.execute("UPDATE desk_routing SET assignee = ?, priority = ? WHERE ticket_id = ?",
                               (assignee, priority, ticket["ticket_id"]))
            connection.execute("""
                INSERT INTO desk_routing_history
                    (ticket_id, actor, old_assignee, new_assignee, old_priority, new_priority)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (ticket["ticket_id"], actor, old["assignee"], assignee, old["priority"], priority))


def add_reply(connection, ticket, actor, is_staff, *, reopen=False):
    body = request.form.get("body", "").strip()
    internal = request.form.get("internal") == "1"
    raw_guide = request.form.get("guide_id", "")
    guide_id = request.form.get("guide_id", type=int)
    if not body or len(body) > 5000:
        abort(400, "Enter a reply of 1 to 5,000 characters.")
    if not is_staff and (internal or raw_guide):
        abort(400, "Only IT support can add internal notes or attach guides.")
    if raw_guide and (guide_id is None or not any(g["guide_id"] == guide_id for g in published_guides(connection))):
        abort(400, "Choose a published guide.")
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        current = connection.execute("""
            SELECT t.status, t.user_id, r.assignee FROM tickets t
            LEFT JOIN desk_routing r USING (ticket_id) WHERE t.ticket_id = ?
        """, (ticket["ticket_id"],)).fetchone()
        if current is None or (not is_staff and current["user_id"] != actor):
            abort(404)
        if reopen and current["status"] != "RESOLVED":
            abort(409, "Only resolved tickets can be reopened.")
        reactivated = not is_staff and current["status"] == "WAITING_ON_STUDENT"
        reply_body = f"Reopen reason: {body}" if reopen else body
        connection.execute("""
            INSERT INTO desk_replies(ticket_id, author, body, internal, guide_id) VALUES (?, ?, ?, ?, ?)
        """, (ticket["ticket_id"], actor, reply_body, internal, guide_id))
        if reopen or reactivated:
            connection.execute("UPDATE tickets SET status = 'IN_PROGRESS' WHERE ticket_id = ?",
                               (ticket["ticket_id"],))
            connection.execute("""
                INSERT INTO ticket_history(ticket_id, changed_by, field_changed, old_value, new_value)
                VALUES (?, ?, 'status', ?, 'IN_PROGRESS')
            """, (ticket["ticket_id"], actor, current["status"]))
        if is_staff and not internal:
            connection.execute("""
                INSERT INTO desk_notifications(user_id, ticket_id, message) VALUES (?, ?, 'IT support replied')
            """, (ticket["user_id"], ticket["ticket_id"]))
        elif not is_staff:
            connection.execute("""
                INSERT INTO desk_notifications(user_id, ticket_id, message)
                SELECT user_id, ?, ? FROM users
                WHERE role = 'IT_SUPPORT' AND (? IS NULL OR user_id = ?)
            """, (ticket["ticket_id"], "Student reopened the ticket" if reopen else
                  "Student replied; ticket is active again" if reactivated else "Student replied",
                  current["assignee"], current["assignee"]))


@desk.route("/student/tickets/<int:ticket_id>/conversation", methods=["GET", "POST"])
@student_required
def student_conversation(ticket_id):
    return conversation(ticket_id, g.student_user, False)


@desk.route("/staff/tickets/<int:ticket_id>/conversation", methods=["GET", "POST"])
@support_required
def staff_conversation(ticket_id):
    return conversation(ticket_id, g.staff_user, True)


def notifications(user, is_staff):
    connection = db()
    endpoint = "desk.staff_notifications" if is_staff else "desk.student_notifications"
    if request.method == "POST":
        through = request.form.get("through", type=int)
        if through is None:
            abort(400)
        with connection:
            connection.execute("""
                UPDATE desk_notifications SET read_at = CURRENT_TIMESTAMP
                WHERE user_id = ? AND read_at IS NULL AND notification_id <= ?
            """, (user["user_id"], through))
        return redirect(url_for(endpoint))
    rows = connection.execute("""
        SELECT * FROM desk_notifications WHERE user_id = ?
        ORDER BY (read_at IS NULL) DESC, notification_id DESC LIMIT 50
    """, (user["user_id"],)).fetchall()
    unread = connection.execute("""
        SELECT COUNT(*), MAX(notification_id) FROM desk_notifications WHERE user_id = ? AND read_at IS NULL
    """, (user["user_id"],)).fetchone()
    return render_template("desk_notifications.html", rows=rows, unread=unread[0],
                           through=unread[1], is_staff=is_staff)


@desk.route("/student/updates", methods=["GET", "POST"])
@student_required
def student_notifications():
    return notifications(g.student_user, False)


@desk.route("/staff/updates", methods=["GET", "POST"])
@support_required
def staff_notifications():
    return notifications(g.staff_user, True)


@desk.route("/staff/knowledge", methods=["GET", "POST"])
@support_required
def staff_knowledge():
    connection = db()
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        steps = request.form.get("steps", "").strip()
        category = request.form.get("category")
        state = request.form.get("state")
        raw_id = request.form.get("guide_id", "")
        guide_id = request.form.get("guide_id", type=int)
        if not (0 < len(title) <= 160 and 0 < len(steps) <= 12000 and
                category in CATEGORIES and state in ARTICLE_STATES) or (raw_id and guide_id is None):
            abort(400, "Enter a title, instructions, category and publication status.")
        with connection:
            if guide_id is None:
                guide_id = connection.execute("""
                    INSERT INTO knowledge_guides(category, title, troubleshooting_steps, source_reference)
                    VALUES (?, ?, ?, 'Staff knowledge base')
                """, (category, title, steps)).lastrowid
            elif not connection.execute("""
                UPDATE knowledge_guides SET category = ?, title = ?, troubleshooting_steps = ?
                WHERE guide_id = ?
            """, (category, title, steps, guide_id)).rowcount:
                abort(404)
            connection.execute("""
                INSERT INTO desk_guide_state(guide_id, state) VALUES (?, ?)
                ON CONFLICT(guide_id) DO UPDATE SET state = excluded.state
            """, (guide_id, state))
        flash("Article saved.", "success")
        return redirect(url_for("desk.staff_knowledge", edit=guide_id))

    rows = connection.execute("""
        SELECT k.*, COALESCE(s.state, 'PUBLISHED') AS state
        FROM knowledge_guides k LEFT JOIN desk_guide_state s USING (guide_id)
        ORDER BY k.category, k.title, k.guide_id
    """).fetchall()
    edit = request.args.get("edit", type=int)
    article = next((row for row in rows if row["guide_id"] == edit), None)
    if edit is not None and article is None:
        abort(404)
    return render_template("desk_articles.html", rows=rows, article=article,
                           categories=CATEGORIES, states=ARTICLE_STATES)


@desk.get("/staff/reports")
@support_required
def report():
    connection = db()
    by_category = connection.execute("""
        WITH first_reply AS (
            SELECT m.ticket_id, MIN(m.created_at) AS replied_at
            FROM desk_replies m JOIN users u ON u.user_id = m.author
            WHERE m.internal = 0 AND u.role = 'IT_SUPPORT' GROUP BY m.ticket_id
        )
        SELECT COALESCE(t.corrected_category, t.suggested_category, 'UNCLASSIFIED') AS category,
               COUNT(*) AS total,
               SUM(t.status IN ('OPEN', 'IN_PROGRESS')) AS active,
               SUM(t.status IN ('OPEN', 'IN_PROGRESS') AND t.created_at <= datetime('now', '-7 days')) AS aged,
               COUNT(f.replied_at) AS answered,
               ROUND(AVG((julianday(f.replied_at) - julianday(t.created_at)) * 1440), 1) AS first_reply_minutes
        FROM tickets t LEFT JOIN first_reply f USING (ticket_id)
        GROUP BY 1 ORDER BY total DESC, category
    """).fetchall()
    if request.args.get("format") == "csv":
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow(["Category", "Total", "Active", "Active aged 7+ days",
                         "Tickets with staff replies", "Mean first reply (minutes)"])
        writer.writerows(by_category)
        return Response(output.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=support-summary.csv"})
    return render_template("desk_report.html", rows=by_category)
