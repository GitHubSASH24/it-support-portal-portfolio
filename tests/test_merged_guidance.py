"""Check the guidance flag used by the merged suggestions template."""

import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import app as portal
from auth_fixtures import student_client


class MergedGuidanceTests(TestCase):
    def test_general_and_saved_guidance_are_labelled(self):
        with TemporaryDirectory() as temp:
            database = Path(temp) / 'guidance.db'
            with closing(sqlite3.connect(database)) as db, db:
                db.executescript((Path(portal.app.root_path) / 'schema.sql').read_text())
            with patch.object(portal, 'DATABASE', database), patch.object(portal, 'classify', return_value='AUDIO'):
                client = student_client(portal)
                response = client.post('/suggestions', data={'description': 'My headset has no sound'})
                self.assertEqual(response.status_code, 200)
                self.assertIn(b'General Troubleshooting Advice', response.data)
                self.assertIn(b'name="description_json"', response.data)
                self.assertIn(b'My Tickets', response.data)
                with closing(sqlite3.connect(database)) as db, db:
                    db.execute('INSERT INTO knowledge_guides (category, title, troubleshooting_steps, source_reference) VALUES (?, ?, ?, ?)', ('AUDIO', 'Synthetic fixture', 'Fixture guidance only', 'test fixture'))
                response = client.post('/suggestions', data={'description': 'My headset has no sound'})
                self.assertEqual(response.status_code, 200)
                self.assertIn(b'Recommended Troubleshooting Steps', response.data)
                self.assertIn(b'Fixture guidance only', response.data)
                self.assertNotIn(b'General Troubleshooting Advice', response.data)

                # Internal source references must not be exposed to students.
                self.assertNotIn(b'Source Reference:', response.data)
                self.assertNotIn(b'id="guide-source"', response.data)
                self.assertNotIn(b'test fixture', response.data)

                # Verify that source references remain stored for traceability.
                with closing(sqlite3.connect(database)) as db:
                    stored_reference = db.execute(
                        'SELECT source_reference FROM knowledge_guides WHERE category = ?',
                        ('AUDIO',)
                    ).fetchone()

                self.assertEqual(stored_reference, ('test fixture',))
