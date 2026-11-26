import json
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.utils import timezone

from .models import Attempt, Progress, TrainingSession
from .services import import_repertoire


class TrainingClockTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('timed-player')
        self.client.force_login(self.user)
        self.rep = import_repertoire(self.user, 'Timed', 'white', '1. e4 e5 2. Nf3 Nc6 3. Bb5 *')
        self.session = TrainingSession.objects.create(user=self.user, repertoire=self.rep,
            queue=list(Progress.objects.filter(user=self.user).order_by('node_id').values_list('node_id', flat=True)))
        self.base = f'/session/{self.session.pk}/'

    def state(self):
        return self.client.get(self.base + 'state/').json()

    def act(self, action, **extra):
        self.session.refresh_from_db()
        return self.client.post(self.base + 'action/', json.dumps({
            'action': action, 'revision': self.session.revision, 'request_id': str(uuid.uuid4()), **extra}), content_type='application/json')

    def test_clock_starts_on_first_state_and_reload_does_not_reset_it(self):
        self.assertIsNone(self.session.timer_started_at)
        first = self.state()
        self.assertEqual(first['duration_ms'], 30000)
        self.assertEqual(first['attempts_left'], 3)
        self.session.refresh_from_db()
        start = self.session.timer_started_at
        with patch('trainer.training.timezone.now', return_value=start + timedelta(seconds=7)):
            second = self.state()
        self.assertEqual(second['remaining_ms'], 23000)
        self.session.refresh_from_db()
        self.assertEqual(self.session.timer_started_at, start)

    def test_three_wrong_moves_reveal_course_answer_without_leaking_it_early(self):
        self.state()
        for index, move in enumerate(['d2d4', 'g1f3', 'c2c4']):
            data = self.act('move', move=move).json()
            self.assertEqual(data['attempts_left'], 2-index)
            if index < 2:
                self.assertEqual(data['feedback'], 'Неверный ход, попробуйте еще раз.')
                self.assertNotIn('answers', data)
                self.assertFalse(data['answered'])
                self.assertEqual(data['incorrect_played']['uci'], move)
                self.assertNotEqual(data['incorrect_played']['fen'], data['node']['fen'])
        self.assertTrue(data['answered'])
        self.assertTrue(data['revealed'])
        self.assertEqual(data['reveal_reason'], 'attempts')
        self.assertEqual(data['played']['uci'], 'e2e4')
        self.assertEqual(self.act('move', move='d2d4').status_code, 400)
        self.assertEqual(Progress.objects.filter(reviews__gt=0).count(), 0)

    def test_illegal_move_does_not_use_a_try(self):
        self.state()
        self.assertEqual(self.act('move', move='e2e5').status_code, 400)
        self.assertEqual(self.state()['attempts_left'], 3)

    def test_expiration_is_enforced_on_server_and_late_correct_move_is_not_accepted(self):
        self.state()
        self.session.refresh_from_db()
        with patch('trainer.training.timezone.now', return_value=self.session.timer_started_at + timedelta(seconds=31)):
            data = self.act('move', move='e2e4').json()
        self.assertEqual(data['reveal_reason'], 'timeout')
        self.assertEqual(data['remaining_ms'], 0)
        self.assertTrue(data['failed'])
        self.assertTrue(data['answered'])
        self.assertEqual(data['played']['uci'], 'e2e4')

    def test_get_state_reveals_an_expired_task_once(self):
        self.state()
        self.session.refresh_from_db()
        with patch('trainer.training.timezone.now', return_value=self.session.timer_started_at + timedelta(seconds=35)):
            first, second = self.state(), self.state()
        self.assertEqual(first['reveal_reason'], 'timeout')
        self.assertEqual(first['revision'], second['revision'])

    def test_pause_freezes_time_and_resume_preserves_remaining_budget(self):
        self.state()
        self.session.refresh_from_db()
        at_pause = self.session.timer_started_at + timedelta(seconds=6)
        with patch('trainer.training.timezone.now', return_value=at_pause):
            data = self.act('pause').json()
        self.assertTrue(data['paused'])
        self.assertEqual(data['remaining_ms'], 24000)
        later = at_pause + timedelta(hours=1)
        with patch('trainer.training.timezone.now', return_value=later):
            self.assertEqual(self.state()['remaining_ms'], 24000)
            self.assertEqual(self.act('move', move='e2e4').status_code, 409)
            resumed = self.act('resume').json()
        self.assertFalse(resumed['paused'])
        self.assertEqual(resumed['remaining_ms'], 24000)
        with patch('trainer.training.timezone.now', return_value=later + timedelta(seconds=25)):
            self.assertEqual(self.state()['reveal_reason'], 'timeout')

    def test_duplicates_do_not_spend_extra_attempts(self):
        self.state()
        self.session.refresh_from_db()
        payload = {'action':'move', 'move':'d2d4', 'revision':self.session.revision, 'request_id':str(uuid.uuid4())}
        for _ in range(2):
            data = self.client.post(self.base+'action/', json.dumps(payload), content_type='application/json').json()
            self.assertEqual(data['attempts_left'], 2)
        self.assertEqual(Attempt.objects.filter(session=self.session, action='move').count(), 1)
        self.assertNotIn('incorrect_played', data)

    def test_next_move_resets_timer_and_attempts_but_keeps_variant_failure(self):
        self.state()
        for move in ['d2d4', 'g1f3', 'c2c4']:
            self.act('move', move=move)
        data = self.act('continue').json()
        self.assertEqual(data['cursor'], 0)
        self.assertEqual(data['line_index'], 2)
        self.assertEqual(data['node']['uci'], 'e7e5')
        self.assertEqual(data['replies'][0]['uci'], 'e7e5')
        self.assertEqual(data['attempts_left'], 3)
        self.assertGreater(data['remaining_ms'], 29900)
        self.assertFalse(data['revealed'])
        self.assertTrue(data['failed'])
        self.assertEqual(Progress.objects.get(user=self.user).reviews, 0)
        for move in ['g1f3', 'f1b5']:
            self.act('move', move=move)
            data = self.act('continue').json()
        self.assertTrue(data['variant_complete'])
        data = self.act('continue').json()
        self.assertTrue(data['done'])
        self.assertEqual(data['forgotten'], 1)
        self.assertEqual(Attempt.objects.get(session=self.session, rating__isnull=False).rating, 1)

    def test_pause_requires_csrf_and_other_user_cannot_resume(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(self.base+'action/', '{}', content_type='application/json').status_code, 403)
        self.client.force_login(User.objects.create_user('another-timed-player'))
        self.assertEqual(self.act('resume').status_code, 404)
