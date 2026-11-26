import json
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Progress, TrainingSession
from .services import import_repertoire


class PendingVariantsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('pending-owner')
        self.client.force_login(self.user)
        self.rep = import_repertoire(self.user, 'Two chapters', 'white',
            '[Chapter "One"]\n[Lesson "Introduction"]\n\n{Read this.} *\n\n'
            '[Chapter "One"]\n[Lesson "Branches"]\n\n1. e4 e5 (1... c5) *\n\n'
            '[Chapter "One"]\n[Lesson "Scheduled"]\n\n1. d4 d5 *\n\n'
            '[Chapter "Two"]\n[Lesson "Unlearned"]\n\n1. c4 e5 *\n\n'
            '[Chapter "Two"]\n[Lesson "Review"]\n\n1. Nf3 d5 *')
        self.first, self.second = list(self.rep.chapters.all())
        self.leaf = self.first.nodes.get(uci='e7e5')
        self.other_branch = self.first.nodes.get(uci='c7c5')
        self.scheduled = self.first.nodes.get(uci='d7d5')
        Progress.objects.filter(node=self.scheduled).update(reviews=1, due=timezone.now()+timedelta(days=2))
        Progress.objects.filter(node__chapter=self.second, node__parent__uci='g1f3').update(reviews=1, due=timezone.now()-timedelta(days=1))

    def begin(self, **fields):
        response = self.client.post(reverse('start', args=[self.rep.pk]), fields)
        self.assertEqual(response.status_code, 302)
        self.session = TrainingSession.objects.get(pk=response.url.split('/')[2])
        return self.state()

    def state(self):
        return self.client.get(reverse('state', args=[self.session.pk])).json()

    def act(self, action, **extra):
        self.session.refresh_from_db()
        response = self.client.post(reverse('action', args=[self.session.pk]), json.dumps({
            'action':action, 'request_id':str(uuid.uuid4()), 'revision':self.session.revision, **extra}),
            content_type='application/json')
        self.assertEqual(response.status_code, 200)
        return response.json()

    def ids(self, data):
        return {variant['id'] for group in data['pending_variants']['chapters'] for variant in group['variants']}

    def test_single_variant_launch_lists_whole_chapter_and_keeps_scope_after_reload(self):
        data = self.begin(variant=self.leaf.pk)
        self.assertEqual(self.session.scope_chapter_id, self.first.pk)
        self.assertEqual(data['pending_variants']['scope'], 'chapter')
        self.assertEqual([c['id'] for c in data['pending_variants']['chapters']], [self.first.pk])
        self.assertIn(self.other_branch.pk, self.ids(data))
        self.assertEqual(self.session.queue, [self.leaf.pk])
        self.assertEqual(self.state()['pending_variants'], data['pending_variants'])

    def test_chapter_launch_hides_other_chapters_and_scheduled_variants(self):
        data = self.begin(chapter=self.first.pk)
        self.assertEqual(data['pending_variants']['title'], 'One')
        self.assertNotIn(self.scheduled.pk, self.ids(data))
        self.assertTrue(self.ids(data).issubset(set(self.first.nodes.values_list('id', flat=True))))

    def test_course_launch_groups_all_chapters_and_is_private(self):
        other = User.objects.create_user('pending-stranger')
        import_repertoire(other, 'Private course', 'white', '[Event "Private title"]\n\n1. d4 *')
        data = self.begin()
        self.assertIsNone(self.session.scope_chapter_id)
        self.assertEqual(data['pending_variants']['scope'], 'course')
        self.assertEqual([c['id'] for c in data['pending_variants']['chapters']], [self.first.pk, self.second.pk])
        self.assertEqual(data['pending_variants']['count'], 5)
        self.assertNotIn('Private', json.dumps(data))
        self.assertNotIn('fen', json.dumps(data['pending_variants']))
        statuses = {v['status'] for c in data['pending_variants']['chapters'] for v in c['variants']}
        self.assertEqual(statuses, {'new', 'review', 'information'})

    def test_current_variant_is_marked_and_disappears_only_on_completion(self):
        data = self.begin(variant=self.leaf.pk)
        current = [v for c in data['pending_variants']['chapters'] for v in c['variants'] if v['current']]
        self.assertEqual([v['id'] for v in current], [self.leaf.pk])
        wrong = self.act('move', move='d2d4')
        self.assertIn(self.leaf.pk, self.ids(wrong))
        correct = self.act('move', move='e2e4')
        self.assertIn(self.leaf.pk, self.ids(correct))
        completed = self.act('continue')
        self.assertTrue(completed['variant_complete'])
        self.assertNotIn(self.leaf.pk, self.ids(completed))
        self.assertIn(self.other_branch.pk, self.ids(completed))
        with patch('trainer.training.timezone.now', return_value=timezone.now()+timedelta(minutes=2)):
            self.assertNotIn(self.leaf.pk, self.ids(self.state()))

    def test_read_information_disappears_from_pending_list(self):
        before = self.begin(chapter=self.first.pk)
        info = self.first.nodes.get(depth=0, children__isnull=True)
        self.assertIn(info.pk, self.ids(before))
        self.client.post(reverse('complete_information', args=[self.rep.pk, self.first.pk, info.pk]))
        after = self.state()
        self.assertNotIn(info.pk, self.ids(after))
        self.assertEqual(after['pending_variants']['count'], before['pending_variants']['count']-1)

    def test_unlearned_variant_is_listed_even_with_future_due(self):
        Progress.objects.filter(node=self.other_branch).update(due=timezone.now()+timedelta(days=2))
        data = self.begin(variant=self.leaf.pk)
        self.assertIn(self.other_branch.pk, self.ids(data))

    def test_sidebar_is_not_limited_to_thirty_queue_entries(self):
        self.rep = import_repertoire(self.user, 'Many', 'white', '\n\n'.join(
            f'[Chapter "Many"]\n[Lesson "Line {i}"]\n\n1. e4 e5 *' for i in range(35)))
        data = self.begin()
        self.assertEqual(len(self.session.queue), 30)
        self.assertEqual(data['pending_variants']['count'], 35)
        self.assertEqual(len(self.ids(data)), 35)
