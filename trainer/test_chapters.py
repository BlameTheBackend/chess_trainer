from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Node, TrainingSession
from .services import import_repertoire


class ChapterTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('chapter-owner')
        self.client.force_login(self.user)
        self.rep = import_repertoire(self.user, 'Book', 'white',
            '[Event "First chapter"]\n\n1. e4 e5 2. Nf3 *\n\n'
            '[Event "Second chapter"]\n\n1. d4 d5 2. c4 *')
        self.first, self.second = list(self.rep.chapters.all())

    def url(self, chapter):
        return reverse('chapter', args=[self.rep.pk, chapter.pk])

    def test_repertoire_lists_chapters_without_loading_board(self):
        response = self.client.get(reverse('repertoire', args=[self.rep.pk]))
        self.assertContains(response, 'First chapter')
        self.assertContains(response, 'Second chapter')
        self.assertContains(response, self.url(self.second))
        self.assertNotContains(response, 'id="board"')
        self.assertEqual([c.total for c in response.context['chapters']], [1, 1])

    def test_chapter_only_includes_own_variations(self):
        response = self.client.get(self.url(self.second))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'id="board"')
        self.assertEqual([v['id'] for v in response.context['variants']],
                         list(self.second.nodes.filter(children__isnull=True).values_list('id', flat=True)))
        self.assertContains(response, 'variation-card')

    def test_variation_opens_only_selected_branch(self):
        rep = import_repertoire(self.user, 'Branches', 'white', '1. e4 e5 (1... c5) 2. Nf3 Nc6 *')
        chapter = rep.chapters.get()
        response = self.client.get(reverse('chapter', args=[rep.pk, chapter.pk]))
        self.assertEqual(len(response.context['variants']), 2)
        leaf = chapter.nodes.get(uci='c7c5')
        response = self.client.get(reverse('variation', args=[rep.pk, chapter.pk, leaf.pk]))
        self.assertContains(response, 'id="board"')
        self.assertNotContains(response, f'href="/repertoire/{rep.pk}/export/"')
        self.assertEqual([n['uci'] for n in response.context['chapters'][0]['nodes']], ['', 'e2e4', 'c7c5'])
        root = chapter.nodes.get(parent=None)
        self.assertEqual(self.client.get(reverse('variation', args=[rep.pk, chapter.pk, root.pk])).status_code, 404)

    def test_variation_rejects_foreign_chapter_and_other_user(self):
        leaf = self.first.nodes.get(children__isnull=True)
        url = reverse('variation', args=[self.rep.pk, self.second.pk, leaf.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        url = reverse('variation', args=[self.rep.pk, self.first.pk, leaf.pk])
        self.client.force_login(User.objects.create_user('variant-stranger'))
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_chapter_card_counts_branches_and_real_progress(self):
        from .models import Progress
        Progress.objects.filter(user=self.user, node__chapter=self.first).update(reviews=1)
        response = self.client.get(reverse('repertoire', args=[self.rep.pk]))
        chapters = list(response.context['chapters'])
        self.assertEqual([c.variants for c in chapters], [1, 1])
        self.assertEqual([c.percent for c in chapters], [100, 0])
        self.assertContains(response, 'chapter-card')

    def test_training_is_scoped_to_selected_chapter(self):
        for mode in ['review', 'learn']:
            response = self.client.post(reverse('start', args=[self.rep.pk]),
                                        {'chapter': self.second.pk, 'mode': mode})
            self.assertEqual(response.status_code, 302)
            session = TrainingSession.objects.get(pk=response.url.split('/')[2])
            self.assertTrue(session.queue)
            self.assertEqual(set(Node.objects.filter(pk__in=session.queue)
                                 .values_list('chapter_id', flat=True)), {self.second.pk})

    def test_training_can_be_scoped_to_one_variant(self):
        rep = import_repertoire(self.user, 'Branch quiz', 'white', '1. e4 e5 (1... c5 2. Nf3) 2. Bc4 *')
        chapter = rep.chapters.get()
        leaf = chapter.nodes.get(uci='g1f3')
        response = self.client.post(reverse('start', args=[rep.pk]), {'chapter':chapter.pk, 'variant':leaf.pk})
        session = TrainingSession.objects.get(pk=response.url.split('/')[2])
        self.assertEqual(session.queue, [leaf.pk])
        response = self.client.post(reverse('start', args=[self.rep.pk]), {'variant':leaf.pk})
        self.assertEqual(response.status_code, 404)

    def test_chapter_cannot_be_accessed_through_another_repertoire(self):
        other = import_repertoire(self.user, 'Other', 'white', '1. e4 *')
        url = reverse('chapter', args=[other.pk, self.first.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(reverse('start', args=[other.pk]),
                                         {'chapter': self.first.pk}).status_code, 404)

    def test_other_user_cannot_access_or_train_chapter(self):
        self.client.force_login(User.objects.create_user('stranger'))
        self.assertEqual(self.client.get(self.url(self.first)).status_code, 404)
        self.assertEqual(self.client.post(reverse('start', args=[self.rep.pk]),
                                         {'chapter': self.first.pk}).status_code, 404)
