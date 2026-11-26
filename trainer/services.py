import io
import chess
import chess.pgn
from django.db import transaction
from .models import Repertoire, Chapter, Node, Progress
from .training import remaining_ms, training_feedback, session_line, QUIZ_DURATION_MS, MAX_WRONG_ATTEMPTS
from .pending_variants import pending_variants, next_pending_variant
from django.urls import reverse

MAX_PGN_NODES = 50_000
MAX_PGN_DEPTH = 1_000

@transaction.atomic
def import_repertoire(user,title,color,source):
    stream = io.StringIO(source.lstrip('\ufeff'))
    games = []
    total = 0
    try:
        while True:
            game = chess.pgn.read_game(stream)
            if game is None:
                break
            if game.errors or not game.board().is_valid():
                raise ValueError('PGN содержит недопустимые ходы или начальную позицию.')
            if not game.variations and not game.comment.strip():
                # Some course exports contain standalone result markers.
                continue
            stack = [(game,0)]
            while stack:
                n, depth = stack.pop()
                total += 1
                if total > MAX_PGN_NODES:
                    raise ValueError(f'Допустимо до {MAX_PGN_NODES} узлов.')
                if depth > MAX_PGN_DEPTH:
                    raise ValueError('Ветка слишком длинная. Сократите её и повторите импорт.')
                stack.extend((c,depth+1) for c in n.variations)
            games.append(game)
    except (RecursionError,IndexError) as exc:
        raise ValueError('Слишком сложный или повреждённый PGN.') from exc
    if not games:
        raise ValueError('Не удалось найти партии в PGN.')
    rep = Repertoire.objects.create(owner=user,title=title,color=color,source=source)
    cards = []
    grouped_chapters = {}
    for i, game in enumerate(games):
        chapter_name = game.headers.get('Chapter', '').strip()
        if chapter_name and chapter_name in grouped_chapters:
            chapter = grouped_chapters[chapter_name]
        else:
            chapter = Chapter.objects.create(repertoire=rep,title=(chapter_name or game.headers.get('Event') or f'Глава {i+1}')[:200],order=i)
            if chapter_name:
                grouped_chapters[chapter_name] = chapter
        stack = [(game,None,0,0,game.board(),'',False)]
        while stack:
            source_node,parent,depth,order,board,san,trainable = stack.pop()
            node = Node.objects.create(chapter=chapter,parent=parent,fen=board.fen(),uci=source_node.move.uci() if source_node.move else '',san=san,comment=source_node.comment,depth=depth,order=i if parent is None else order,title=(game.headers.get('Lesson') or game.headers.get('Event') or '')[:200] if parent is None else '')
            trainable = trainable or bool(source_node.variations and board.turn == (color == 'white'))
            if not source_node.variations and trainable:
                cards.append(Progress(user=user,node=node))
            for j, child in reversed(list(enumerate(source_node.variations))):
                child_board = board.copy(stack=False)
                child_san = board.san(child.move)
                child_board.push(child.move)
                stack.append((child,node,depth+1,j,child_board,child_san,trainable))
    if not cards and any(g.variations for g in games):
        raise ValueError('В этом PGN нет заданий для выбранного цвета.')
    Progress.objects.bulk_create(cards)
    return rep

def node_data(node):
    return {'id':node.id,'parent':node.parent_id,'fen':node.fen,'uci':node.uci,'san':node.san,'comment':node.comment,'depth':node.depth}

def session_data(s):
    data = {'id':str(s.id),'revision':s.revision,'cursor':s.cursor,'total':len(s.queue),'done':s.cursor>=len(s.queue),'failed':s.failed,'answered':s.answered,'mode':s.mode}
    data.update(paused=s.paused, remaining_ms=remaining_ms(s), duration_ms=QUIZ_DURATION_MS,
                variant_complete=s.variant_complete,
                attempts_left=max(0, MAX_WRONG_ATTEMPTS-s.wrong_attempts),
                revealed=bool(s.reveal_reason), reveal_reason=s.reveal_reason, feedback=training_feedback(s))
    if data['done']:
        data['correct'] = s.attempts.filter(action='continue',rating=3).count()
        data['forgotten'] = s.attempts.filter(action='continue',rating=1).count()
        data['next_due'] = Progress.objects.filter(user=s.user, node_id__in=s.queue).order_by('due').values_list('due', flat=True).first()
        leaf = Node.objects.filter(pk=s.queue[-1], chapter__repertoire_id=s.repertoire_id).first() if s.queue else None
        data['return_url'] = reverse('variation', args=[s.repertoire_id, leaf.chapter_id, leaf.pk]) if leaf else reverse('repertoire', args=[s.repertoire_id])
        return data
    data['pending_variants'] = pending_variants(s)
    data['next_variant'] = next_pending_variant(s, data['pending_variants'])
    line = session_line(s)
    node = line[s.line_index]
    board = chess.Board(node.fen)
    played_index = s.line_index + int(bool(s.chosen))
    data.update(node=node_data(node),chapter=line[-1].chapter.title,
                variant_id=line[-1].pk, variant_title=line[0].title or line[-1].chapter.title,
                line_index=s.line_index, line_total=len(line)-1,
                legal=[] if s.variant_complete else [m.uci() for m in board.legal_moves],
                history=' '.join(n.san for n in line[1:played_index+1]),
                notation=[node_data(n) for n in line[:played_index+1]],
                color=s.repertoire.color)
    if s.variant_complete:
        data['next_due'] = Progress.objects.get(user=s.user, node=line[-1]).due
    elif s.answered:
        data['answers'] = [node_data(line[s.line_index+1])]
    if s.chosen:
        data['played'] = node_data(line[s.line_index+1])
    return data
