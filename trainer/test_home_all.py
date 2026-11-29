import json
import uuid
from datetime import timedelta
from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from .models import Progress, TrainingSession
from .services import import_repertoire

class HomeAllCoursesTests(TestCase):
    def test_all_courses_reviews_both_sides_and_excludes_other_users_and_future(self):
        user = User.objects.create_user('home-player')
        other = User.objects.create_user('other-player')
        white = import_repertoire(user, 'White course', 'white', '1. e4 e5 *')
        black = import_repertoire(user, 'Black course', 'black', '1. e4 e5 *')
        future = import_repertoire(user, 'Future course', 'white', '1. d4 d5 *')
        import_repertoire(other, 'Private course', 'white', '1. c4 e5 *')
        Progress.objects.filter(user=user, node__chapter__repertoire=future).update(due=timezone.now()+timedelta(days=1))
        self.client.force_login(user)
        home = self.client.get('/')
        self.assertContains(home, 'White course')
        self.assertNotContains(home, 'Private course')
        self.assertNotContains(self.client.get('/?filter=due'), 'Future course')
        self.assertEqual(self.client.get('/start-all/').status_code, 405)
        response = self.client.post('/start-all/')
        session = TrainingSession.objects.get(pk=response.url.split('/')[2])
        self.assertTrue(session.all_courses)
        self.assertEqual(len(session.queue), 2)
        base = response.url
        state = self.client.get(base+'state/').json()
        self.assertEqual(state['color'], 'white')
        self.assertEqual(state['pending_variants']['scope'], 'all')
        self.assertEqual(state['pending_variants']['count'], 2)
        def act(action, **extra):
            nonlocal state
            response = self.client.post(base+'action/', json.dumps({'action': action, 'revision': state['revision'], 'request_id': str(uuid.uuid4()), **extra}), content_type='application/json')
            self.assertEqual(response.status_code, 200, response.content)
            state = response.json()
        act('move', move='e2e4')
        act('continue')
        self.assertTrue(state['variant_complete'])
        act('continue')
        self.assertEqual(state['color'], 'black')
        self.assertEqual(state['node']['uci'], 'e2e4')
        self.assertIn('e7e5', state['legal'])
        session.refresh_from_db()
        self.assertEqual(session.repertoire, black)
        act('move', move='e7e5')
        act('continue')
        self.assertTrue(state['variant_complete'])
        self.assertIsNone(state['next_variant'])
        self.assertEqual(Progress.objects.filter(user=user, reviews=1).count(), 2)
