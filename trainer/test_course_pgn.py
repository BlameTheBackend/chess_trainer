from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .services import import_repertoire


class CoursePgnTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('course-reader')
        self.client.force_login(self.user)

    def test_chapters_lessons_and_text_introductions_are_preserved(self):
        source = ('\ufeff[Event "Welcome"]\n[Chapter "Basics"]\n[Lesson "Introduction"]\n\n'
                  '{Read the introduction.} *\n\n*\n\n'
                  '[Event "Line"]\n[Chapter "Basics"]\n[Lesson "First lesson"]\n\n'
                  '1. d4 {Control the centre.} d5 2. Bf4 *\n\n'
                  '[Event "Second line"]\n[Chapter "Advanced"]\n\n1. e4 *')
        rep = import_repertoire(self.user, 'Course', 'white', source)
        self.assertEqual(list(rep.chapters.values_list('title', flat=True)), ['Basics', 'Advanced'])
        chapter = rep.chapters.first()
        self.assertEqual(list(chapter.nodes.filter(parent=None).values_list('title', flat=True)),
                         ['Introduction', 'First lesson'])
        response = self.client.get(reverse('chapter', args=[rep.pk, chapter.pk]))
        self.assertEqual(len(response.context['variants']), 2)
        self.assertContains(response, 'Introduction')
        intro = chapter.nodes.get(parent=None, title='Introduction')
        response = self.client.get(reverse('variation', args=[rep.pk, chapter.pk, intro.pk]))
        self.assertContains(response, 'Read the introduction.')
        leaf = chapter.nodes.get(uci='c1f4')
        response = self.client.get(reverse('variation', args=[rep.pk, chapter.pk, leaf.pk]))
        self.assertContains(response, 'data-node-id=')
        self.assertContains(response, '>d4</button>')
        self.assertContains(response, 'Control the centre.')
        self.assertNotContains(response, 'name="mode" value="learn"')
        self.assertEqual(rep.source, source)

    def test_notation_is_rendered_without_javascript_and_escapes_comments(self):
        rep = import_repertoire(self.user, 'FEN', 'white',
            '[SetUp "1"]\n[FEN "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR b KQkq - 0 24"]\n\n'
            '24... e5 {<script>alert(1)</script>} 25. e4 *')
        chapter = rep.chapters.get()
        leaf = chapter.nodes.get(children__isnull=True)
        response = self.client.get(reverse('variation', args=[rep.pk, chapter.pk, leaf.pk]))
        self.assertContains(response, '24...')
        self.assertContains(response, '>e5</button>')
        self.assertContains(response, '25.')
        self.assertContains(response, '&lt;script&gt;alert(1)&lt;/script&gt;')
        self.assertNotContains(response, '<script>alert(1)</script>')
