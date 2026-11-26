import json
import uuid
from datetime import timedelta
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.utils import timezone

from .models import Attempt, Progress, TrainingSession
from .services import import_repertoire
from .training import session_line


class VariantTrainingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('line-player')
        self.client.force_login(self.user)

    def begin(self, pgn='1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 *', color='white', leaf=None, rep=None):
        self.rep = rep or import_repertoire(self.user, 'Whole line', color, pgn)
        response = self.client.post(f'/repertoire/{self.rep.pk}/start/', {'variant':leaf} if leaf else {})
        self.assertEqual(response.status_code, 302)
        self.session = TrainingSession.objects.get(pk=response.url.split('/')[2])
        self.base = f'/session/{self.session.pk}/'
        return self.state()

    def state(self):
        return self.client.get(self.base+'state/').json()

    def act(self, action, **extra):
        self.session.refresh_from_db()
        response = self.client.post(self.base+'action/', json.dumps({
            'action':action, 'revision':self.session.revision, 'request_id':str(uuid.uuid4()), **extra}),
            content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def finish(self):
        data = self.state()
        cursor = data['cursor']
        while not data['done'] and data['cursor'] == cursor:
            self.session.refresh_from_db()
            if not data['answered']:
                self.act('move', move=session_line(self.session)[self.session.line_index+1].uci)
            data = self.act('continue')
        return data

    def test_entire_line_in_order_and_schedule_only_at_end(self):
        first = self.begin()
        self.assertEqual(first['node']['depth'], 0)
        self.assertEqual(first['total'], 1)
        for move, reply in [('e2e4','e7e5'), ('g1f3','b8c6'), ('f1b5','a7a6')]:
            played = self.act('move', move=move)
            self.assertTrue(played['answered'])
            self.assertEqual(Progress.objects.get(user=self.user).reviews, 0)
            advanced = self.act('continue')
            self.assertEqual(advanced['replies'][0]['uci'], reply)
        self.assertTrue(advanced['variant_complete'])
        self.assertFalse(advanced['done'])
        advanced = self.act('continue')
        self.assertTrue(advanced['done'])
        self.assertEqual(advanced['correct'], 1)
        self.assertEqual(Progress.objects.get(user=self.user).reviews, 1)
        self.assertIsNotNone(advanced['next_due'])

    def test_black_starts_after_white_and_plays_the_full_selected_line(self):
        data = self.begin('1. e4 e5 2. Nf3 Nc6 3. Bb5 *', color='black')
        self.assertEqual(data['node']['uci'], 'e2e4')
        self.act('move', move='e7e5')
        data = self.act('continue')
        self.assertEqual(data['node']['uci'], 'g1f3')
        self.assertEqual(data['line_index'], 3)
        self.act('move', move='b8c6')
        data = self.act('continue')
        self.assertEqual(data['replies'][0]['uci'], 'f1b5')
        self.assertTrue(data['variant_complete'])
        data = self.act('continue')
        self.assertTrue(data['done'])

    def test_repetition_uses_exact_selected_branch_and_schedules_independently(self):
        rep = import_repertoire(self.user, 'Branches', 'white', '1. e4 e5 2. Nf3 (2. Bc4) Nc6 *')
        leaf = rep.chapters.get().nodes.get(uci='f1c4')
        self.begin(rep=rep, leaf=leaf.pk)
        self.act('move', move='e2e4')
        self.act('continue')
        wrong = self.act('move', move='g1f3')
        self.assertFalse(wrong['answered'])
        self.assertNotIn('answers', wrong)
        self.act('move', move='f1c4')
        self.assertTrue(self.act('continue')['variant_complete'])
        done = self.act('continue')
        self.assertEqual(Attempt.objects.get(session=self.session, rating__isnull=False).rating, 1)
        self.assertEqual(Progress.objects.get(node=leaf).reviews, 1)
        self.assertEqual(Progress.objects.exclude(node=leaf).get().reviews, 0)

    def test_early_error_survives_later_correct_moves_and_reload(self):
        self.begin()
        self.act('move', move='d2d4')
        self.act('move', move='e2e4')
        self.act('continue')
        reloaded = self.state()
        self.assertEqual(reloaded['node']['uci'], 'e7e5')
        self.assertTrue(reloaded['failed'])
        self.assertEqual(reloaded['attempts_left'], 3)
        done = self.finish()
        self.assertEqual(done['forgotten'], 1)
        self.assertEqual(Attempt.objects.get(session=self.session, rating__isnull=False).rating, 1)

    def test_duplicate_middle_continue_does_not_skip_next_move(self):
        self.begin()
        self.act('move', move='e2e4')
        self.session.refresh_from_db()
        payload = {'action':'continue', 'revision':self.session.revision, 'request_id':str(uuid.uuid4())}
        for _ in range(2):
            result = self.client.post(self.base+'action/', json.dumps(payload), content_type='application/json').json()
            self.assertEqual(result['line_index'], 2)
        self.assertEqual(Attempt.objects.filter(session=self.session, action='continue').count(), 1)

    def test_manual_rating_and_skipping_an_unanswered_move_are_rejected(self):
        self.begin()
        for action in ['rate', 'continue']:
            response = self.client.post(self.base+'action/', json.dumps({
                'action':action, 'rating':4, 'revision':0, 'request_id':str(uuid.uuid4())}), content_type='application/json')
            self.assertEqual(response.status_code, 400)
        html = self.client.get(self.base)
        self.assertNotContains(html, 'data-rating')
        self.assertNotContains(html, 'насколько легко')
        self.assertNotContains(html, 'Ещё один шаг вперёд')
        self.assertNotContains(html, 'id="complete"')

    def test_single_variant_can_continue_to_next_pending_in_its_chapter(self):
        rep = import_repertoire(self.user, 'Sequential', 'white',
            '[Chapter "One"]\n[Lesson "Alpha"]\n\n1. e4 e5 *\n\n'
            '[Chapter "One"]\n[Lesson "Beta"]\n\n1. d4 d5 *\n\n'
            '[Chapter "Two"]\n\n1. c4 e5 *')
        first = rep.chapters.get(title='One')
        alpha, beta = first.nodes.get(parent__uci='e2e4'), first.nodes.get(parent__uci='d2d4')
        self.begin(rep=rep, leaf=alpha.pk)
        self.act('move', move='e2e4')
        completed = self.act('continue')
        self.assertEqual(completed['next_variant']['id'], beta.pk)
        self.assertTrue(completed['variant_complete'])
        self.assertEqual(Progress.objects.get(node=alpha).reviews, 1)
        self.assertEqual(Progress.objects.get(node=beta).reviews, 0)
        next_variant = self.act('continue')
        self.assertEqual(next_variant['variant_id'], beta.pk)
        self.assertGreater(next_variant['remaining_ms'], 29900)
        self.assertEqual(Progress.objects.get(node=alpha).reviews, 1)

    def test_last_variant_has_no_automatic_next_and_keeps_completed_position(self):
        self.begin('1. e4 *')
        self.act('move', move='e2e4')
        completed = self.act('continue')
        self.assertTrue(completed['variant_complete'])
        self.assertIsNone(completed['next_variant'])
        self.assertEqual(completed['node']['uci'], 'e2e4')
        self.assertEqual(self.state()['node'], completed['node'])

    def test_clean_repetitions_extend_interval_and_error_resets_it(self):
        self.begin('1. e4 *')
        rep = self.rep
        leaf = Progress.objects.get(user=self.user).node_id
        at = timezone.now()
        for index, interval in enumerate([timedelta(hours=4), timedelta(days=1), timedelta(days=3)]):
            with patch('trainer.training.timezone.now', return_value=at):
                if index:
                    self.begin(rep=rep, leaf=leaf)
                self.finish()
            progress = Progress.objects.get(node_id=leaf)
            self.assertEqual(progress.due-at, interval)
            self.assertEqual(progress.review_level, index+1)
            at = progress.due
        with patch('trainer.training.timezone.now', return_value=at):
            self.begin(rep=rep, leaf=leaf)
            self.act('hint')
            self.finish()
        progress.refresh_from_db()
        self.assertEqual(progress.due-at, timedelta(hours=4))
        self.assertEqual(progress.review_level, 1)

    def test_new_variant_clears_failure_and_starts_from_its_root(self):
        self.begin('1. e4 (1. d4 d5 2. c4) *')
        self.act('hint')
        data = self.act('continue')
        self.assertTrue(data['variant_complete'])
        data = self.act('continue')
        self.assertEqual(data['cursor'], 1)
        self.assertFalse(data['failed'])
        self.assertEqual(data['line_index'], 0)
        done = self.finish()
        self.assertEqual(done['correct'], 1)
        self.assertEqual(done['forgotten'], 1)

    def test_completed_variant_survives_reload_without_starting_next_clock(self):
        self.begin('1. e4 (1. d4 d5 2. c4) *')
        self.act('move', move='e2e4')
        completed = self.act('continue')
        self.assertTrue(completed['variant_complete'])
        self.assertEqual(completed['node']['uci'], 'e2e4')
        self.assertEqual(completed['cursor'], 0)
        progress = Progress.objects.get(node_id=completed['variant_id'])
        due = progress.due
        with patch('trainer.training.timezone.now', return_value=timezone.now()+timedelta(hours=1)):
            reloaded = self.state()
        self.assertTrue(reloaded['variant_complete'])
        self.assertEqual(reloaded['node'], completed['node'])
        self.assertEqual(reloaded['remaining_ms'], completed['remaining_ms'])
        self.assertFalse(reloaded['revealed'])
        progress.refresh_from_db()
        self.assertEqual(progress.reviews, 1)
        self.assertEqual(progress.due, due)
        self.assertEqual(Progress.objects.exclude(pk=progress.pk).get().reviews, 0)
        next_variant = self.act('continue')
        self.assertEqual(next_variant['cursor'], 1)
        self.assertFalse(next_variant['variant_complete'])
        self.assertGreater(next_variant['remaining_ms'], 29900)

    def test_migration_preserves_old_due_dates_and_active_queue(self):
        rep = import_repertoire(self.user, 'Legacy', 'white', '1. e4 e5 (1... c5 2. Nf3) 2. Bc4 *')
        nodes = list(rep.chapters.get().nodes.all())
        root = next(n for n in nodes if n.parent_id is None)
        prompts = [n for n in nodes if n.uci in ('e7e5', 'c7c5')]
        due = timezone.now()+timedelta(days=2)
        Progress.objects.filter(user=self.user).delete()
        Progress.objects.create(user=self.user, node=root, reviews=2, due=due)
        for prompt in prompts:
            Progress.objects.create(user=self.user, node=prompt, reviews=1, due=due+timedelta(days=1))
        old = TrainingSession.objects.create(user=self.user, repertoire=rep,
            queue=[root.pk]+[p.pk for p in prompts], answered=True, chosen='e2e4')
        attempt = Attempt.objects.create(session=old, node=root, request_id=uuid.uuid4(), action='move', correct=True)
        module = import_module('trainer.migrations.0004_variant_training')
        module.convert_to_variants(apps, SimpleNamespace(connection=connection))
        cards = Progress.objects.filter(user=self.user)
        self.assertEqual(cards.count(), 2)
        self.assertEqual(set(cards.values_list('reviews', flat=True)), {1})
        self.assertEqual(set(cards.values_list('due', flat=True)), {due})
        self.assertFalse(cards.filter(node__children__isnull=False).exists())
        old.refresh_from_db()
        self.assertEqual(set(old.queue), set(cards.values_list('node_id', flat=True)))
        self.assertFalse(old.answered)
        self.assertTrue(Attempt.objects.filter(pk=attempt.pk).exists())
