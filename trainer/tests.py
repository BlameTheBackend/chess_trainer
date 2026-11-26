import json
import uuid
from pathlib import Path
from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase, Client
from django.utils import timezone
from .services import import_repertoire
from .models import Repertoire, Progress, TrainingSession, Attempt, Node
from .training import session_line

class TrainerTests(TestCase):
    def setUp(self):
        self.user=User.objects.create_user('alice',password='TestPass123!')
        self.other=User.objects.create_user('bob',password='TestPass123!')
        self.client.force_login(self.user)
        self.rep=import_repertoire(self.user,'Italian','white',(Path(settings.BASE_DIR)/'examples/italian.pgn').read_text(encoding='utf-8'))
    def begin(self,mode='review',rep=None):
        response=self.client.post(f'/repertoire/{(rep or self.rep).pk}/start/',{'mode':mode})
        self.assertEqual(response.status_code,302)
        return TrainingSession.objects.get(pk=response.url.split('/')[2])
    def act(self,s,kind,**kwargs):
        s.refresh_from_db()
        payload={'request_id':str(uuid.uuid4()),'revision':s.revision,'action':kind,**kwargs}
        return self.client.post(f'/session/{s.pk}/action/',json.dumps(payload),content_type='application/json')
    def finish_variant(self,s):
        s.refresh_from_db()
        cursor = s.cursor
        while s.cursor == cursor and s.cursor < len(s.queue):
            if not s.answered:
                self.assertEqual(self.act(s,'move',move=session_line(s)[s.line_index+1].uci).status_code,200)
            response = self.act(s,'continue')
            self.assertEqual(response.status_code,200)
            s.refresh_from_db()
        return response.json()
    def test_import_branches_comments_and_cards(self):
        self.assertEqual(self.rep.chapters.count(),1)
        self.assertEqual(self.rep.chapters.first().nodes.filter(uci='e1g1').count(),2)
        self.assertTrue(self.rep.chapters.first().nodes.filter(comment__contains='центр').exists())
        self.assertEqual(Progress.objects.filter(user=self.user).count(),2)
    def test_invalid_pgn_rolls_back(self):
        before=Repertoire.objects.count()
        with self.assertRaises(ValueError): import_repertoire(self.user,'Broken','white','1. e4 e5 2. Bh6 *')
        self.assertEqual(Repertoire.objects.count(),before)
    def test_empty_pgn(self):
        with self.assertRaises(ValueError): import_repertoire(self.user,'Empty','white','garbage')
    def test_upload_and_export(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        response=self.client.post('/import/',{'title':'New','color':'white','file':SimpleUploadedFile('a.pgn',b'1. d4 d5 *')})
        self.assertEqual(response.status_code,302)
        rep=Repertoire.objects.get(title='New')
        self.assertEqual(self.client.get(f'/repertoire/{rep.pk}/export/').content.decode(),'1. d4 d5 *')
    def test_all_pages_render(self):
        for url in ['/', '/import/',f'/repertoire/{self.rep.pk}/']:
            self.assertEqual(self.client.get(url).status_code,200)
        s=self.begin()
        self.assertEqual(self.client.get(f'/session/{s.pk}/').status_code,200)
    def test_signup_login(self):
        self.client.logout()
        self.assertEqual(self.client.get('/').status_code,302)
        self.assertEqual(self.client.get('/accounts/login/').status_code,200)
        response=self.client.post('/accounts/signup/',{'username':'charlie','password1':'StrongTest567!','password2':'StrongTest567!'})
        self.assertEqual(response.status_code,302)
        self.assertEqual(self.client.get('/').status_code,200)
    def test_other_users_cannot_access(self):
        s=self.begin()
        self.client.force_login(self.other)
        for url in [f'/repertoire/{self.rep.pk}/',f'/repertoire/{self.rep.pk}/export/',f'/session/{s.pk}/',f'/session/{s.pk}/state/']:
            self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.post(f'/repertoire/{self.rep.pk}/start/').status_code,404)
        self.assertEqual(self.act(s,'hint').status_code,404)
    def test_no_answers_leak_before_guess(self):
        s=self.begin()
        data=self.client.get(f'/session/{s.pk}/state/').json()
        self.assertNotIn('answers',data)
    def test_successful_review_schedules_and_persists(self):
        s=self.begin()
        progress=Progress.objects.get(user=self.user,node_id=s.queue[0])
        self.assertTrue(self.act(s,'move',move='e2e4').json()['answered'])
        progress.refresh_from_db()
        self.assertEqual(progress.reviews,0)
        self.finish_variant(s)
        progress.refresh_from_db()
        self.assertEqual(progress.reviews,1)
        self.assertGreater(progress.due,timezone.now())
        self.client.logout(); self.client.force_login(self.user)
        self.assertEqual(self.client.get(f'/session/{s.pk}/state/').json()['cursor'],1)
    def test_hint_and_correction_preserve_failure(self):
        s=self.begin()
        self.assertIn('answers',self.act(s,'hint').json())
        self.finish_variant(s)
        self.assertEqual(Attempt.objects.get(session=s,action='continue',rating__isnull=False).rating,1)
    def test_wrong_legal_move(self):
        s=self.begin()
        data=self.act(s,'move',move='d2d4').json()
        self.assertTrue(data['failed']); self.assertFalse(data['answered'])
        self.assertEqual(Progress.objects.get(node_id=s.queue[0]).reviews,0)
    def test_illegal_move_does_not_advance(self):
        s=self.begin()
        self.assertEqual(self.act(s,'move',move='e2e5').status_code,400)
        s.refresh_from_db(); self.assertEqual(s.revision,0)
    def test_duplicate_completion_is_idempotent(self):
        rep=import_repertoire(self.user,'Short','white','1. e4 *')
        s=self.begin(rep=rep); self.act(s,'move',move='e2e4'); s.refresh_from_db()
        payload={'request_id':str(uuid.uuid4()),'revision':s.revision,'action':'continue'}
        for _ in range(2): self.assertEqual(self.client.post(f'/session/{s.pk}/action/',json.dumps(payload),content_type='application/json').status_code,200)
        self.assertEqual(Progress.objects.get(node_id=s.queue[0]).reviews,1)
        s.refresh_from_db(); self.assertEqual(s.cursor,0)
        self.assertTrue(s.variant_complete)
        self.act(s,'continue')
        self.assertEqual(Progress.objects.get(node_id=s.queue[0]).reviews,1)
    def test_stale_tab_rejected(self):
        s=self.begin(); self.act(s,'hint')
        response=self.client.post(f'/session/{s.pk}/action/',json.dumps({'request_id':str(uuid.uuid4()),'revision':0,'action':'hint'}),content_type='application/json')
        self.assertEqual(response.status_code,409)
    def test_learning_schedules_only_on_complete_variant(self):
        s=self.begin('learn'); self.act(s,'move',move='e2e4')
        self.assertEqual(Progress.objects.get(node_id=s.queue[0]).reviews,0)
        self.finish_variant(s)
        self.assertEqual(Progress.objects.get(node_id=s.queue[0]).reviews,1)
    def test_castling(self):
        rep=import_repertoire(self.user,'Castle','white','[SetUp "1"]\n[FEN "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1"]\n\n1. O-O *')
        s=self.begin(rep=rep)
        self.assertTrue(self.act(s,'move',move='e1g1').json()['answered'])
    def test_promotion(self):
        rep=import_repertoire(self.user,'Promote','white','[SetUp "1"]\n[FEN "7k/P7/8/8/8/8/8/7K w - - 0 1"]\n\n1. a8=N *')
        s=self.begin(rep=rep)
        self.assertTrue(self.act(s,'move',move='a7a8n').json()['answered'])
    def test_en_passant(self):
        rep=import_repertoire(self.user,'EP','white','[SetUp "1"]\n[FEN "7k/8/8/3pP3/8/8/8/7K w - d6 0 1"]\n\n1. exd6 *')
        s=self.begin(rep=rep)
        self.assertTrue(self.act(s,'move',move='e5d6').json()['answered'])
    def test_csrf_required(self):
        c=Client(enforce_csrf_checks=True); c.force_login(self.user)
        self.assertEqual(c.post('/demo/').status_code,403)
    def test_complete_session(self):
        s=self.begin()
        for _ in s.queue:
            data=self.finish_variant(s)
        self.assertTrue(data['done'])
        self.assertEqual(data['correct'],len(s.queue))
