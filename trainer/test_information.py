import json
import uuid

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse

from .models import Progress, TrainingSession
from .services import import_repertoire


class InformationLessonTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('information-reader')
        self.client.force_login(self.user)
        self.rep = import_repertoire(self.user, 'Book', 'white',
            '[Chapter "Chapter"]\n[Lesson "Introduction"]\n\n{Read the introduction.} *\n\n'
            '[Chapter "Chapter"]\n[Lesson "First moves"]\n\n1. e4 {Control the center.} e5 *')
        self.chapter = self.rep.chapters.get()
        self.info = self.chapter.nodes.get(depth=0, children__isnull=True)
        self.leaf = self.chapter.nodes.get(uci='e7e5')

    def url(self, name, node):
        return reverse(name, args=[self.rep.pk, self.chapter.pk, node.pk])

    def test_first_study_label_changes_only_after_completing_variant(self):
        url = self.url('variation', self.leaf)
        self.assertContains(self.client.get(url), 'Изучить вариант')
        response = self.client.post(reverse('start', args=[self.rep.pk]), {'variant': self.leaf.pk})
        session = TrainingSession.objects.get(pk=response.url.split('/')[2])
        for action, extra in [('move', {'move':'e2e4'}), ('continue', {})]:
            session.refresh_from_db()
            response = self.client.post(reverse('action', args=[session.pk]), json.dumps({
                'action':action, 'request_id':str(uuid.uuid4()), 'revision':session.revision, **extra}), content_type='application/json')
            self.assertEqual(response.status_code, 200)
            if action == 'move':
                self.assertContains(self.client.get(url), 'Изучить вариант')
        self.assertTrue(response.json()['variant_complete'])
        self.assertContains(self.client.get(url), 'Повторить вариант')
        self.assertNotContains(self.client.get(url), 'Изучить вариант')

    def test_reading_alone_does_not_mark_information_as_studied(self):
        response = self.client.get(self.url('variation', self.info))
        self.assertContains(response, 'Продолжить →')
        self.assertNotContains(response, 'Изучить вариант')
        self.assertFalse(Progress.objects.filter(node=self.info).exists())

    def test_continue_marks_information_studied_and_opens_next_variant(self):
        url = self.url('complete_information', self.info)
        response = self.client.post(url)
        self.assertRedirects(response, self.url('variation', self.leaf))
        self.assertEqual(Progress.objects.get(user=self.user, node=self.info).reviews, 1)
        self.assertTrue(self.client.get(self.url('variation', self.info)).context['studied'])
        response = self.client.get(reverse('chapter', args=[self.rep.pk, self.chapter.pk]))
        introduction = next(v for v in response.context['variants'] if v['id'] == self.info.pk)
        self.assertEqual(introduction['percent'], 100)
        self.assertEqual(introduction['learned'], 1)
        self.assertFalse(introduction['due'])
        self.assertEqual(response.context['due'], 1)
        self.client.post(url)
        self.assertEqual(Progress.objects.get(node=self.info).reviews, 1)

    def test_completed_information_is_not_queued_for_training(self):
        self.client.post(self.url('complete_information', self.info))
        for mode in ['review', 'learn']:
            response = self.client.post(reverse('start', args=[self.rep.pk]), {'mode':mode})
            session = TrainingSession.objects.get(pk=response.url.split('/')[2])
            self.assertEqual(session.queue, [self.leaf.pk])

    def test_last_information_lesson_returns_to_chapter(self):
        rep = import_repertoire(self.user, 'Notes', 'white', '[Event "Notes"]\n\n{Only information.} *')
        chapter = rep.chapters.get()
        node = chapter.nodes.get()
        response = self.client.post(reverse('complete_information', args=[rep.pk, chapter.pk, node.pk]))
        self.assertRedirects(response, reverse('chapter', args=[rep.pk, chapter.pk]))

    def test_only_information_can_be_marked_without_playing(self):
        self.assertEqual(self.client.post(self.url('complete_information', self.leaf)).status_code, 404)
        root = self.chapter.nodes.get(depth=0, children__isnull=False)
        self.assertEqual(self.client.post(self.url('complete_information', root)).status_code, 404)

    def test_completion_requires_post_csrf_and_ownership(self):
        url = self.url('complete_information', self.info)
        self.assertEqual(self.client.get(url).status_code, 405)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(url).status_code, 403)
        self.client.force_login(User.objects.create_user('information-stranger'))
        self.assertEqual(self.client.post(url).status_code, 404)
        self.assertFalse(Progress.objects.filter(node=self.info).exists())

    def test_json_completion_returns_next_without_redirect_and_saves_once(self):
        url = self.url('complete_information', self.info)
        for _ in range(2):
            response = self.client.post(url, HTTP_ACCEPT='application/json')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {'studied':True, 'next_url':self.url('variation', self.leaf)})
        self.assertEqual(Progress.objects.get(node=self.info).reviews, 1)
        response = self.client.get(self.url('variation', self.info))
        self.assertContains(response, 'data-tool="auto-next"')
