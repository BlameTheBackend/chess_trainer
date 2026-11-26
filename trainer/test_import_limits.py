from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase

from .models import Node, Repertoire
from .services import import_repertoire


def knight_game(plies):
    moves = ['Nf3', 'Nf6', 'Ng1', 'Ng8']
    return '[Event "Limit test"]\n\n' + ' '.join(moves[i % 4] for i in range(plies)) + ' *\n\n'


class ImportLimitTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('importer')

    def test_depth_1000_is_accepted(self):
        rep = import_repertoire(self.user, 'Deep', 'white', knight_game(1000))
        node = Node.objects.get(chapter__repertoire=rep, depth=1000)
        self.assertEqual(node.san, 'Ng8')
        self.assertEqual(node.fen.split()[0], 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR')

    def test_more_than_5000_nodes_is_accepted(self):
        rep = import_repertoire(self.user, 'Large', 'white', knight_game(300) * 17)
        self.assertEqual(Node.objects.filter(chapter__repertoire=rep).count(), 5117)

    def test_depth_1001_is_rejected_without_saving(self):
        with self.assertRaisesMessage(ValueError, 'Ветка слишком длинная'):
            import_repertoire(self.user, 'Too deep', 'white', knight_game(1001))
        self.assertFalse(Repertoire.objects.exists())

    def test_total_node_limit_includes_all_chapters(self):
        with patch('trainer.services.MAX_PGN_NODES', 10):
            import_repertoire(self.user, 'Exact', 'white', knight_game(4) * 2)
            with self.assertRaisesMessage(ValueError, '10'):
                import_repertoire(self.user, 'Too large', 'white', knight_game(4) * 3)
        self.assertEqual(Repertoire.objects.count(), 1)
