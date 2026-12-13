"""The public account chooser only navigates to approved sign-in pages."""
from unittest import TestCase
import app as portal


class AccountChoiceTests(TestCase):
    def test_valid_account_choices_navigate_without_creating_identity(self):
        for account in ['/student/login', '/staff/login']:
            client = portal.app.test_client()
            response = client.get('/choose-account', query_string={'account': account})
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response.location.endswith(account))
            with client.session_transaction() as state:
                self.assertNotIn('user_id', state)
                self.assertNotIn('role', state)

    def test_missing_unrecognised_and_external_destinations_rejected(self):
        for account in [None, '', '/staff/dashboard', 'https://example.com', '//example.com', 'IT_SUPPORT']:
            with self.subTest(account=account):
                client = portal.app.test_client()
                response = client.get('/choose-account', query_string={} if account is None else {'account': account})
                self.assertEqual(response.status_code, 400)
                self.assertIn(b'Choose a student or staff account', response.data)
                with client.session_transaction() as state:
                    self.assertNotIn('user_id', state)
