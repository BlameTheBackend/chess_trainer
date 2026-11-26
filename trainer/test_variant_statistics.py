from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Progress
from .services import import_repertoire
from .statistics import variant_statistics


class VariantStatisticsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('statistics-owner')
        self.client.force_login(self.user)
        self.rep = import_repertoire(self.user, 'Branches', 'white',
            '[Chapter "One chapter"]\n[Lesson "Introduction"]\n\n{Read this first.} *\n\n'
            '[Chapter "One chapter"]\n[Lesson "Two lines"]\n\n'
            '1. e4 e5 (1... c5 2. Nf3) 2. Nf3 *')
        self.chapter = self.rep.chapters.get()
        self.cards = Progress.objects.filter(user=self.user, node__chapter=self.chapter)

    def stats(self):
        return variant_statistics(self.user, [self.chapter])[self.chapter.pk]

    def test_due_cards_are_counted_as_distinct_variants(self):
        self.assertEqual(self.cards.count(), 2)
        with self.assertNumQueries(2):
            stats = self.stats()
        self.assertEqual(stats['total'], 2)
        self.assertEqual(stats['due'], 2)
        self.assertEqual(stats['learned'], 0)
        self.assertEqual(stats['percent'], 0)

    def test_each_variant_is_counted_once_despite_shared_prefix(self):
        self.cards.update(due=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.stats()['due'], 2)

    def test_only_one_branch_due_marks_one_variant(self):
        self.cards.update(due=timezone.now() + timedelta(days=1))
        self.cards.filter(node__parent__uci='c7c5').update(due=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.stats()['due'], 1)
        self.cards.update(due=timezone.now() + timedelta(days=1))
        self.assertEqual(self.stats()['due'], 0)

    def test_learned_counts_only_fully_reviewed_lines(self):
        self.cards.filter(node__parent__uci='c7c5').update(reviews=1)
        self.assertEqual(self.stats()['learned'], 1)
        self.assertEqual(self.stats()['percent'], 50)
        self.cards.update(reviews=1)
        self.assertEqual(self.stats()['learned'], 2)
        self.assertEqual(self.stats()['percent'], 100)

    def test_counts_match_on_home_course_and_chapter(self):
        for url in ['/', reverse('repertoire', args=[self.rep.pk]),
                    reverse('chapter', args=[self.rep.pk, self.chapter.pk])]:
            response = self.client.get(url)
            self.assertEqual(response.context['total'], 2)
            self.assertEqual(response.context['due'], 2)
            self.assertNotContains(response, 'позиций')
        response = self.client.get(reverse('repertoire', args=[self.rep.pk]))
        self.assertEqual(response.context['chapters'][0].variants, 2)
        self.assertContains(response, 'К повторению: 2')

    def test_home_does_not_include_another_users_course(self):
        other = User.objects.create_user('statistics-other')
        import_repertoire(other, 'Private', 'white', '1. d4 d5 *')
        response = self.client.get('/')
        self.assertEqual(response.context['total'], 2)
        self.assertEqual(response.context['due'], 2)
        self.assertNotContains(response, 'Private')

    def test_text_only_course_does_not_add_review_variants(self):
        rep = import_repertoire(self.user, 'Notes', 'white', '[Event "Notes"]\n\n{Only text.} *')
        stats = variant_statistics(self.user, list(rep.chapters.all()))
        self.assertEqual(next(iter(stats.values()))['total'], 0)
        self.assertEqual(self.client.get('/').context['total'], 2)
