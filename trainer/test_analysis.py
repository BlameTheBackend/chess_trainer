from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class AnalysisPageTests(TestCase):
    def test_analysis_requires_login(self):
        self.assertEqual(self.client.get(reverse('analysis')).status_code, 302)

    def test_analysis_has_board_engine_settings_notation_and_navigation(self):
        self.client.force_login(User.objects.create_user('analyst'))
        response = self.client.get(reverse('analysis'))
        for content in ['id="board"', 'id="engine-toggle"', 'Stockfish 19',
                        'id="engine-lines"', 'id="engine-arrows"', 'id="moves"', 'id="fen-form"', 'href="/analysis/"']:
            self.assertContains(response, content)
        self.assertContains(response, 'aria-label="Движок Stockfish" checked')
