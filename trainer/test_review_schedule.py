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
from django.urls import reverse
from django.utils import timezone

from .models import Attempt, Progress, TrainingSession
from .review_schedule import REVIEW_INTERVALS
from .services import import_repertoire


class ReviewScheduleTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('fixed-review')
        self.client.force_login(self.user)
        self.rep = import_repertoire(self.user, 'Intervals', 'white', '1. e4 *')
        self.progress = Progress.objects.get(user=self.user)

    def complete(self, at, failed=False):
        with patch('trainer.training.timezone.now', return_value=at):
            self.client.force_login(self.user)
            session = TrainingSession.objects.create(user=self.user, repertoire=self.rep, queue=[self.progress.node_id])
            for action, extra in [('hint' if failed else 'move', {} if failed else {'move':'e2e4'}), ('continue', {})]:
                session.refresh_from_db()
                response = self.client.post(reverse('action', args=[session.pk]), json.dumps({
                    'action':action, 'request_id':str(uuid.uuid4()), 'revision':session.revision, **extra}), content_type='application/json')
                self.assertEqual(response.status_code, 200)
        self.progress.refresh_from_db()
        return session

    def test_exact_eight_intervals_and_last_level_is_capped(self):
        self.assertEqual(REVIEW_INTERVALS, (timedelta(hours=4), *[timedelta(days=d) for d in (1,3,7,14,30,90,180)]))
        at = timezone.now()
        for index, interval in enumerate((*REVIEW_INTERVALS, REVIEW_INTERVALS[-1])):
            self.complete(at)
            self.assertEqual(self.progress.due, at+interval)
            self.assertEqual(self.progress.review_level, min(index+1, 8))
            self.assertEqual(self.progress.last_reviewed_at, at)
            at = self.progress.due

    def test_any_failure_resets_to_four_hours_then_success_advances_to_one_day(self):
        at = timezone.now()
        self.complete(at)
        self.complete(at+timedelta(hours=4))
        at += timedelta(days=2)
        self.complete(at, failed=True)
        self.assertEqual(self.progress.review_level, 1)
        self.assertEqual(self.progress.due, at+timedelta(hours=4))
        at = self.progress.due
        self.complete(at)
        self.assertEqual(self.progress.review_level, 2)
        self.assertEqual(self.progress.due, at+timedelta(days=1))

    def test_migration_recovers_consecutive_successes_and_keeps_overdue_work_due(self):
        at = timezone.now()-timedelta(hours=1)
        for index, rating in enumerate([3,1,3]):
            session = TrainingSession.objects.create(user=self.user, repertoire=self.rep, queue=[self.progress.node_id])
            attempt = Attempt.objects.create(session=session, node=self.progress.node, request_id=uuid.uuid4(), action='continue', rating=rating)
            Attempt.objects.filter(pk=attempt.pk).update(created_at=at-timedelta(hours=2-index))
        self.progress.reviews = 3
        self.progress.card = {'last_review': (at-timedelta(days=1)).isoformat()}
        self.progress.due = timezone.now()+timedelta(minutes=10)
        self.progress.save()
        module = import_module('trainer.migrations.0008_fixed_review_intervals')
        module.migrate_schedule(apps, SimpleNamespace(connection=connection))
        self.progress.refresh_from_db()
        self.assertEqual(self.progress.review_level, 2)
        self.assertEqual(self.progress.last_reviewed_at, at)
        self.assertEqual(self.progress.due, at+timedelta(days=1))
        overdue = timezone.now()-timedelta(minutes=5)
        Progress.objects.filter(pk=self.progress.pk).update(due=overdue)
        module.migrate_schedule(apps, SimpleNamespace(connection=connection))
        self.progress.refresh_from_db()
        self.assertEqual(self.progress.due, overdue)


class ChapterReviewCountdownTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('countdown-owner')
        self.client.force_login(self.user)
        self.rep = import_repertoire(self.user, 'Chapter countdown', 'white',
            '[Chapter "One"]\n\n1. e4 e5 *\n\n[Chapter "One"]\n\n1. d4 d5 *')
        self.chapter = self.rep.chapters.get()
        self.cards = Progress.objects.filter(user=self.user)
        self.url = reverse('chapter', args=[self.rep.pk,self.chapter.pk])

    def test_all_reviewed_shows_earliest_deadline(self):
        now = timezone.now()
        self.cards.update(reviews=1, review_level=1, due=now+timedelta(hours=4))
        earliest = now+timedelta(hours=2)
        self.cards.filter(pk=self.cards.first().pk).update(due=earliest)
        response = self.client.get(self.url)
        self.assertEqual(response.context['next_review'], earliest)
        self.assertContains(response, 'До повторения осталось')
        self.assertContains(response, 'id="review-countdown"')

    def test_new_or_due_variant_hides_countdown(self):
        self.cards.update(reviews=1, due=timezone.now()+timedelta(hours=4))
        first = self.cards.first()
        Progress.objects.filter(pk=first.pk).update(reviews=0)
        self.assertNotContains(self.client.get(self.url), 'id="chapter-review-wait"')
        Progress.objects.filter(pk=first.pk).update(reviews=1, due=timezone.now()-timedelta(seconds=1))
        response = self.client.get(self.url)
        self.assertEqual(response.context['due'], 1)
        self.assertNotContains(response, 'id="chapter-review-wait"')

    def test_empty_information_only_chapter_has_no_repeat_countdown(self):
        rep = import_repertoire(self.user, 'Notes', 'white', '[Event "Notes"]\n\n{Only notes.} *')
        chapter = rep.chapters.get()
        response = self.client.get(reverse('chapter', args=[rep.pk, chapter.pk]))
        self.assertNotContains(response, 'id="chapter-review-wait"')

    def test_other_chapter_deadline_does_not_affect_selected_chapter(self):
        due = timezone.now()+timedelta(hours=4)
        self.cards.update(reviews=1, due=due)
        other = import_repertoire(self.user, 'Other', 'white', '1. c4 *')
        Progress.objects.filter(node__chapter__repertoire=other).update(reviews=1, due=timezone.now()+timedelta(seconds=30))
        self.assertEqual(self.client.get(self.url).context['next_review'], due)
