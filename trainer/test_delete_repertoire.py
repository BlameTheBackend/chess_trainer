import uuid

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse

from .models import Attempt, Chapter, Node, Progress, Repertoire, TrainingSession
from .services import import_repertoire


class DeleteRepertoireTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('owner')
        self.client.force_login(self.user)
        self.rep = import_repertoire(self.user, 'Delete me', 'white', '1. e4 e5 2. Nf3 *')
        self.url = reverse('delete_repertoire', args=[self.rep.pk])

    def test_get_only_shows_confirmation(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Delete me')
        self.assertContains(response, 'csrfmiddlewaretoken')
        self.assertTrue(Repertoire.objects.filter(pk=self.rep.pk).exists())
        self.assertTrue(self.rep.chapters.get().nodes.filter(parent__isnull=False).exists())

    def test_delete_cascades_but_preserves_other_repertoire(self):
        keep = import_repertoire(self.user, 'Keep me', 'white', '1. d4 d5 *')
        node = self.rep.chapters.get().nodes.first()
        session = TrainingSession.objects.create(user=self.user, repertoire=self.rep, queue=[node.pk])
        Attempt.objects.create(session=session, node=node, request_id=uuid.uuid4(), action='hint')
        rep_id = self.rep.pk
        response = self.client.post(self.url)
        self.assertRedirects(response, reverse('home'))
        self.assertFalse(Repertoire.objects.filter(pk=rep_id).exists())
        self.assertFalse(Chapter.objects.filter(repertoire_id=rep_id).exists())
        self.assertFalse(TrainingSession.objects.filter(pk=session.pk).exists())
        self.assertFalse(Attempt.objects.exists())
        self.assertFalse(Node.objects.filter(pk=node.pk).exists())
        self.assertEqual(Progress.objects.count(), 1)
        self.assertTrue(keep.chapters.get().nodes.filter(parent__isnull=False).exists())

    def test_non_owner_and_anonymous_cannot_delete(self):
        self.client.force_login(User.objects.create_user('other'))
        for method in [self.client.get, self.client.post]:
            self.assertEqual(method(self.url).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.post(self.url).status_code, 302)
        self.assertTrue(Repertoire.objects.filter(pk=self.rep.pk).exists())

    def test_post_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(self.url).status_code, 403)
        self.assertTrue(Repertoire.objects.filter(pk=self.rep.pk).exists())

    def test_deletes_depth_1000_without_recursive_cascade(self):
        moves = ['Nf3', 'Nf6', 'Ng1', 'Ng8']
        rep = import_repertoire(self.user, 'Deep', 'white', ' '.join(moves * 250) + ' *')
        self.assertEqual(self.client.post(reverse('delete_repertoire', args=[rep.pk])).status_code, 302)
        self.assertFalse(Repertoire.objects.filter(pk=rep.pk).exists())
