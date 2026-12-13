
import sqlite3
import csv
from pathlib import Path
from werkzeug.security import generate_password_hash

BASE_DIR = Path(__file__).resolve().parent
DB_DIR = BASE_DIR / "instance"
DB_PATH = DB_DIR / "support_portal.db"
GUIDES_PATH = BASE_DIR / "data" / "troubleshooting_guides.csv"

DB_DIR.mkdir(exist_ok=True)

with sqlite3.connect(DB_PATH) as conn:
    conn.execute("PRAGMA foreign_keys = ON")

    schema = (BASE_DIR / "schema.sql").read_text(
        encoding="utf-8"
    )
    conn.executescript(schema)

    demo_users = [
        ("Demo Student", "student@example.com", "STUDENT"),
        ("Second Demo Student", "student2@example.com", "STUDENT"),
        ("Demo Staff", "staff@example.com", "STAFF"),
        ("Demo IT Support", "support@example.com", "IT_SUPPORT")
    ]

    for name, email, role in demo_users:
        conn.execute(
            """
            INSERT OR IGNORE INTO users
            (full_name, email, password_hash, role)
            VALUES (?, ?, ?, ?)
            """,
            (
                name,
                email,
                generate_password_hash("DemoPass123!"),
                role
            )
        )
    # Import troubleshooting guides from CSV
    with GUIDES_PATH.open(
        "r", encoding="utf-8-sig", newline=""
    ) as csv_file:
        reader = csv.DictReader(csv_file)

        for guide in reader:
            managed_guide = conn.execute(
                """SELECT 1 FROM knowledge_guides k JOIN desk_guide_state s USING (guide_id)
                   WHERE k.category = ? AND k.source_reference = ? LIMIT 1""",
                (guide["category"], guide["source_reference"]),
            ).fetchone()
            if managed_guide:
                continue
            existing_guide = conn.execute(
                """
                SELECT guide_id
                FROM knowledge_guides
                WHERE category = ?
                  AND guide_id NOT IN (SELECT guide_id FROM desk_guide_state)
                ORDER BY guide_id
                LIMIT 1
                """,
                (guide["category"],)
            ).fetchone()

            if existing_guide is None:
                conn.execute(
                    """
                    INSERT INTO knowledge_guides
                    (category, title, troubleshooting_steps,
                     source_reference)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        guide["category"],
                        guide["title"],
                        guide["troubleshooting_steps"],
                        guide["source_reference"]
                    )
                )
            else:
                conn.execute(
                    """
                    UPDATE knowledge_guides
                    SET title = ?,
                        troubleshooting_steps = ?,
                        source_reference = ?
                    WHERE guide_id = ?
                    """,
                    (
                        guide["title"],
                        guide["troubleshooting_steps"],
                        guide["source_reference"],
                        existing_guide[0]
                    )
                )

    print("Troubleshooting guides imported successfully!")
    conn.commit()

print("Database initialized successfully!")
print(f"Database location: {DB_PATH}")
