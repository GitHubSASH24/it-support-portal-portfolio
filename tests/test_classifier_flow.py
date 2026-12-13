"""Test the classifier flow with temporary synthetic data and SQLite storage."""

import csv
import sqlite3
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import app as portal
from auth_fixtures import student_client
from classifier import ai_classify, build_classifier, keyword_classify
from train_classifier import train
from contextlib import closing

class EscalationForm(HTMLParser):
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "input" and attrs.get("name") == "description_json":
            self.value = attrs["value"]


class ClassifierFlowTest(TestCase):
    def test_training_to_ticket_through_josephs_forms(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            fixture = root / "fixture.csv"
            with fixture.open("w", encoding="utf-8", newline="") as file:
                csv.writer(file).writerows([
                    ("description", "category"),
                    ("identity challenge rejected", "ACCOUNT"),
                    ("credential prompt loops", "ACCOUNT"),
                    ("spreadsheet editor exits", "SOFTWARE"),
                    ("drawing tool update fails", "SOFTWARE"),
                    ("ethernet link drops", "NETWORK"),
                    ("wireless access point fails", "NETWORK"),
                    ("headset volume distortion", "AUDIO"),
                    ("microphone sound crackles", "AUDIO"),
                ])
            model_file = root / "model.joblib"
            model = train(fixture, model_file)
            description = "  Can't hear through my headset.\r\nVolume is distorted.  "
            expected = ai_classify(model, description)
            predictor = build_classifier(model_file, mode="ai")
            self.assertEqual(expected, "AUDIO")
            self.assertIsNot(predictor, keyword_classify)

            database = root / "test.db"
            with closing(sqlite3.connect(database)) as db, db:
                schema = Path(portal.app.root_path) / "schema.sql"
                db.executescript(schema.read_text(encoding="utf-8"))
                db.execute(
                    "INSERT INTO users (full_name, email, password_hash, role) VALUES (?, ?, ?, ?)",
                    ("Demo Student", portal.DEMO_EMAIL, "test", "STUDENT"),
                )

            with patch.object(portal, "DATABASE", database), patch.object(portal, "classify", predictor):
                client = student_client(portal)
                self.assertEqual(client.post("/suggestions", data={"description": " \t"}).status_code, 400)
                self.assertEqual(client.post("/suggestions", data={"description": "x" * 5001}).status_code, 400)
                response = client.post("/suggestions", data={"description": description})
                self.assertEqual(response.status_code, 200)
                self.assertIn(expected, response.get_data(as_text=True))
                with closing(sqlite3.connect(database)) as db, db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM tickets").fetchone(), (0,))

                form = EscalationForm()
                form.feed(response.get_data(as_text=True))
                response = client.post("/escalate", data={"description_json": form.value})
                self.assertEqual(response.status_code, 201)
                self.assertIn('id="ticket-id"', response.get_data(as_text=True))
                with closing(sqlite3.connect(database)) as db, db:
                    ticket = db.execute(
                        "SELECT original_description, suggested_category, status FROM tickets"
                    ).fetchone()
                self.assertEqual(ticket, (description, expected, "OPEN"))

                with closing(sqlite3.connect(database)) as db, db:
                    db.execute("""
                        CREATE TRIGGER simulate_failed_insert BEFORE INSERT ON tickets
                        BEGIN SELECT RAISE(ABORT, 'Simulated ticket write failure'); END
                    """)
                with self.assertLogs(portal.app.logger, "ERROR"):
                    response = client.post("/escalate", data={"description_json": form.value})
                self.assertEqual(response.status_code, 503)
                self.assertIn(b"Unable to save your ticket", response.data)
                with closing(sqlite3.connect(database)) as db, db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM tickets").fetchone(), (1,))

    def test_keyword_rules_and_missing_model_fallback(self):
        with TemporaryDirectory() as temp, self.assertLogs("classifier", "WARNING"):
            fallback = build_classifier(Path(temp) / "missing.joblib", mode="ai")
        self.assertEqual(fallback("The Wi-Fi login fails"), "NETWORK")
        self.assertEqual(fallback("The headset crackles"), "AUDIO")
        self.assertEqual(fallback("A zebra appeared"), "SOFTWARE")

    def test_failed_prediction_falls_back_to_keywords(self):
        class BrokenModel:
            classes_ = ("ACCOUNT", "SOFTWARE", "NETWORK", "AUDIO")

            def predict(self, rows):
                raise RuntimeError("prediction failed")

        with patch("joblib.load", return_value=BrokenModel()), self.assertLogs("classifier", "ERROR"):
            predict = build_classifier(Path("unused.joblib"), mode="ai")
            self.assertEqual(predict("My headset crackles"), "AUDIO")
