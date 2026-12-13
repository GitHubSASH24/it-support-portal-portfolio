"""Task 4.2 dashboard adapted from Joseph's supplied implementation.

Uses the existing session, role guard, CSRF and database connection.
"""
import sqlite3
from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for
from staff_access import db as get_db, support_required as staff_required, validate_post as validate_csrf
from portal_feedback import error_page

app = current_app
dashboard = Blueprint('dashboard', __name__, url_prefix='/staff')
VALID_CATEGORIES = ('ACCOUNT', 'SOFTWARE', 'NETWORK', 'AUDIO')
VALID_STATUSES = ('OPEN', 'IN_PROGRESS', 'RESOLVED', 'CLOSED')

@dashboard.get("/dashboard")
@staff_required
def overview():
    return render_overview()


def render_overview():
    query = request.args.get("q", "").strip()[:200]
    status = request.args.get("status", "")
    category = request.args.get("category", "")
    queue = request.args.get("queue", "")
    if queue not in ("", "mine", "unassigned"):
        abort(400, "Invalid assignment filter.")
    if status and status not in VALID_STATUSES or category and category not in VALID_CATEGORIES:
        abort(400, "Invalid ticket filter.")
    filters = []
    values = []
    if query:
        filters.append("(CAST(ticket_id AS TEXT) = ? OR instr(lower(original_description), lower(?)) > 0)")
        values.extend((query.removeprefix("#"), query))
    if status:
        filters.append("status = ?")
        values.append(status)
    if category:
        filters.append("COALESCE(corrected_category, suggested_category) = ?")
        values.append(category)
    if queue == "mine":
        filters.append("r.assignee = ?")
        values.append(g.staff_user["user_id"])
    elif queue == "unassigned":
        filters.append("r.assignee IS NULL")
    where = " WHERE " + " AND ".join(filters) if filters else ""
    page_size = 20
    requested_page = request.args.get("page", 1, type=int)
    try:
        db = get_db()
        counts = dict.fromkeys(VALID_STATUSES, 0)
        for row in db.execute("SELECT status, COUNT(*) AS total FROM tickets GROUP BY status"):
            counts[row["status"]] = row["total"]
        total = sum(counts.values())
        matched = db.execute(
            "SELECT COUNT(*) FROM tickets LEFT JOIN desk_routing r USING (ticket_id)" + where, values
        ).fetchone()[0]
        pages = max(1, (matched + page_size - 1) // page_size)
        page = min(max(1, requested_page), pages)
        tickets = db.execute(
            """
            SELECT
                ticket_id,
                original_description,
                suggested_category,
                corrected_category,
                status,
                tickets.created_at,
                tickets.updated_at,
                COALESCE(r.priority, 'NORMAL') AS priority,
                u.full_name AS assignee_name
            FROM tickets LEFT JOIN desk_routing r USING (ticket_id)
            LEFT JOIN users u ON u.user_id = r.assignee
            """ + where + """
            ORDER BY
                tickets.created_at DESC,
                ticket_id DESC
            LIMIT ? OFFSET ?
            """,
            [*values, page_size, (page - 1) * page_size],
        ).fetchall()

    except (sqlite3.Error, RuntimeError):

        app.logger.exception(
            "Unable to load tickets"
        )

        return error_page("Unable to load tickets. Please try again later.", 503)

    return render_template(
        "staff_dashboard.html",
        tickets=tickets,
        counts=counts,
        total=total,
        matched=matched,
        query=query,
        selected_status=status,
        selected_category=category,
        queue=queue,
        categories=VALID_CATEGORIES,
        page=page,
        pages=pages,
        staff=g.staff_user
    )


@dashboard.get("/tickets/<int:ticket_id>")
@staff_required
def ticket_detail(ticket_id):

    try:

        db = get_db()

        ticket = db.execute(
            """
            SELECT
                ticket_id,
                user_id,
                original_description,
                suggested_category,
                corrected_category,
                status,
                created_at,
                updated_at
            FROM tickets
            WHERE ticket_id = ?
            """,
            (ticket_id,)
        ).fetchone()

        if ticket is None:

            abort(
                404,
                description="Ticket not found."
            )

        # Retrieve the audit history and
        # the identity of each staff member.

        history = db.execute(
            """
            SELECT
                h.history_id,
                h.ticket_id,
                h.changed_by,
                h.field_changed,
                h.old_value,
                h.new_value,
                h.changed_at,
                u.full_name AS changed_by_name
            FROM ticket_history h
            JOIN users u
                ON h.changed_by = u.user_id
            WHERE h.ticket_id = ?
            ORDER BY h.history_id DESC
            """,
            (ticket_id,)
        ).fetchall()

    except (sqlite3.Error, RuntimeError):

        app.logger.exception(
            "Unable to retrieve ticket"
        )

        return error_page("Unable to retrieve ticket details. Please try again later.", 503)

    return render_template(
        "ticket_detail.html",
        ticket=ticket,
        history=history,
        categories=VALID_CATEGORIES,
        statuses=VALID_STATUSES,
        staff=g.staff_user
    )


@dashboard.post("/tickets/<int:ticket_id>/update")
@staff_required
def update_ticket(ticket_id):

    validate_csrf()
    if set(request.form) - {'corrected_category', 'status', 'csrf_token'}:
        abort(400, description='Unexpected ticket-update fields.')

    corrected_category = request.form.get(
        "corrected_category"
    )

    new_status = request.form.get(
        "status"
    )

    # --------------------------------------
    # SERVER-SIDE CATEGORY VALIDATION
    # --------------------------------------

    if corrected_category is None:

        return error_page("Corrected category field is required.", 400)

    # An empty value represents no correction.

    if corrected_category == "":

        corrected_category = None

    if (
        corrected_category is not None
        and corrected_category not in VALID_CATEGORIES
    ):

        return error_page("Invalid corrected category. Select ACCOUNT, SOFTWARE, NETWORK or AUDIO.", 400)

    # --------------------------------------
    # SERVER-SIDE STATUS VALIDATION
    # --------------------------------------

    if new_status not in VALID_STATUSES:

        return error_page("Invalid ticket status. Select OPEN, IN_PROGRESS, RESOLVED or CLOSED.", 400)

    try:

        db = get_db()

        # Ticket updates and audit records must
        # succeed or fail as one transaction.

        with db:

            db.execute("BEGIN IMMEDIATE")

            ticket = db.execute(
                """
                SELECT
                    ticket_id,
                    corrected_category,
                    status
                FROM tickets
                WHERE ticket_id = ?
                """,
                (ticket_id,)
            ).fetchone()

            if ticket is None:

                abort(
                    404,
                    description="Ticket not found."
                )

            changes = []

            # Record category changes.

            if (
                ticket["corrected_category"]
                != corrected_category
            ):

                changes.append(
                    (
                        "corrected_category",
                        ticket["corrected_category"],
                        corrected_category
                    )
                )

            # Record status changes.

            if ticket["status"] != new_status:

                changes.append(
                    (
                        "status",
                        ticket["status"],
                        new_status
                    )
                )

            # Only update when values have changed.

            if changes:

                # Original description and suggested
                # category are deliberately excluded.

                db.execute(
                    """
                    UPDATE tickets
                    SET
                        corrected_category = ?,
                        status = ?,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE ticket_id = ?
                    """,
                    (
                        corrected_category,
                        new_status,
                        ticket_id
                    )
                )

                # ------------------------------
                # RECORD TICKET AUDIT HISTORY
                # ------------------------------

                for (
                    field,
                    old_value,
                    new_value
                ) in changes:

                    db.execute(
                        """
                        INSERT INTO ticket_history (
                            ticket_id,
                            changed_by,
                            field_changed,
                            old_value,
                            new_value,
                            changed_at
                        )
                        VALUES (
                            ?, ?, ?, ?, ?,
                            CURRENT_TIMESTAMP
                        )
                        """,
                        (
                            ticket_id,
                            g.staff_user["user_id"],
                            field,
                            old_value,
                            new_value
                        )
                    )

        # --------------------------------------
        # CONFIRM SUCCESSFUL DATABASE COMMIT
        # --------------------------------------

        if changes:

            flash(
                "Ticket updated successfully.",
                "success"
            )

            app.logger.info(
                "Ticket %s updated by staff user %s",
                ticket_id,
                g.staff_user["user_id"]
            )

        else:

            flash(
                "No changes were required.",
                "info"
            )

    except (sqlite3.Error, RuntimeError):

        # The transaction context manager rolls
        # back changes if an exception occurs.

        app.logger.exception(
            "Ticket update failed"
        )

        return error_page("Unable to save ticket changes. No changes were saved. Please try again later.", 503)

    return redirect(
        url_for(
            "dashboard.ticket_detail",
            ticket_id=ticket_id
        )
    )
