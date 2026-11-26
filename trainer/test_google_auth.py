from urllib.parse import parse_qs, urlparse

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings


@override_settings(
    GOOGLE_OAUTH_ENABLED=True,
    SOCIALACCOUNT_PROVIDERS={'google': {
        'SCOPE': ['profile', 'email'], 'OAUTH_PKCE_ENABLED': True,
        'APPS': [{'client_id': 'test-client', 'secret': 'test-secret', 'key': ''}],
    }},
)
class GoogleAuthTests(TestCase):
    def test_buttons_render(self):
        for url in ['/accounts/login/', '/accounts/signup/']:
            self.assertContains(self.client.get(url), 'action="/accounts/google/login/')

    @override_settings(GOOGLE_OAUTH_ENABLED=False)
    def test_disabled_button_without_credentials(self):
        response = self.client.get('/accounts/login/')
        self.assertContains(response, 'disabled aria-describedby="google-unavailable"')
        self.assertNotContains(response, 'action="/accounts/google/login/')

    def test_post_redirects_to_google_with_state_and_pkce(self):
        response = self.client.post('/accounts/google/login/')
        self.assertEqual(response.status_code, 302)
        target = urlparse(response.url)
        self.assertEqual(target.hostname, 'accounts.google.com')
        query = parse_qs(target.query)
        self.assertEqual(query['client_id'], ['test-client'])
        self.assertEqual(query['redirect_uri'], ['http://testserver/accounts/google/login/callback/'])
        self.assertIn('state', query)
        self.assertIn('code_challenge', query)

    def test_get_does_not_start_oauth_and_post_requires_csrf(self):
        self.assertEqual(self.client.get('/accounts/google/login/').status_code, 200)
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post('/accounts/google/login/').status_code, 403)

    def test_callback_rejects_unrequested_code(self):
        self.client.get('/accounts/google/login/callback/?code=forged&state=invalid')
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertFalse(User.objects.exists())
