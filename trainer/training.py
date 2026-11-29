import chess
from django.utils import timezone

from .models import Node, Progress
from .pending_variants import next_pending_variant
from .review_schedule import REVIEW_INTERVALS, next_review_level

QUIZ_DURATION_MS = 30_000
MAX_WRONG_ATTEMPTS = 3


def session_line(session):
    """The queue contains leaves: each card represents one complete PGN line."""
    leaf_id = session.queue[session.cursor]
    cached = getattr(session, '_line', None)
    if cached and cached[-1].pk == leaf_id:
        return cached
    leaf = Node.objects.select_related('chapter').get(pk=leaf_id)
    nodes = {n.pk: n for n in leaf.chapter.nodes.all()}
    line = [leaf]
    while line[-1].parent_id:
        line.append(nodes[line[-1].parent_id])
    session._line = list(reversed(line))
    return session._line


def start_variant(session):
    session.line_index = 0
    if session.cursor < len(session.queue):
        line = session_line(session)
        if session.all_courses:
            session.repertoire = line[-1].chapter.repertoire
        if chess.Board(line[0].fen).turn != (session.repertoire.color == 'white'):
            session.line_index = 1
    session.failed = False
    reset_question(session)


def reset_question(session):
    session.variant_complete = False
    session.answered = False
    session.chosen = ''
    session.wrong_attempts = 0
    session.reveal_reason = ''
    session.paused = False
    session.time_remaining_ms = QUIZ_DURATION_MS
    session.timer_started_at = None


def remaining_ms(session, now=None):
    now = now or timezone.now()
    elapsed = (now - session.timer_started_at).total_seconds() * 1000 if session.timer_started_at else 0
    return max(0, session.time_remaining_ms - int(elapsed))


def freeze_clock(session, now=None):
    session.time_remaining_ms = remaining_ms(session, now)
    session.timer_started_at = None


def reveal_answer(session, reason, now=None):
    freeze_clock(session, now)
    session.failed = True
    session.answered = True
    session.paused = False
    session.reveal_reason = reason
    session.chosen = session_line(session)[session.line_index + 1].uci
    if reason == 'timeout':
        session.time_remaining_ms = 0


def sync_clock(session, now=None):
    """Start on first visit, or reveal an expired task using server time."""
    if session.mode != 'review' or session.answered or session.paused or session.cursor >= len(session.queue):
        return False
    now = now or timezone.now()
    if session.timer_started_at is None:
        session.timer_started_at = now
        session.save(update_fields=['timer_started_at'])
    elif remaining_ms(session, now) <= 0:
        reveal_answer(session, 'timeout', now)
        session.revision += 1
        session.save()
        return True
    return False


def schedule_variant(session, leaf):
    progress = Progress.objects.select_for_update().get(user=session.user, node=leaf)
    rating = 1 if session.failed else 3
    progress.review_level = next_review_level(progress.review_level, session.failed)
    progress.last_reviewed_at = timezone.now()
    progress.due = progress.last_reviewed_at + REVIEW_INTERVALS[progress.review_level - 1]
    progress.reviews += 1
    progress.save()
    return rating


def advance_line(session):
    """Play the opponent's reply; schedule only after the entire line is done."""
    if session.variant_complete:
        if session.cursor + 1 == len(session.queue):
            upcoming = next_pending_variant(session)
            if upcoming:
                if upcoming['information']:
                    return [], None
                session.queue = [*session.queue, upcoming['id']]
        session.cursor += 1
        start_variant(session)
        if session.mode == 'review' and session.cursor < len(session.queue):
            session.timer_started_at = timezone.now()
        return [], None
    line = session_line(session)
    index = session.line_index + 1
    replies = []
    if index < len(line) - 1:
        index += 1
        replies.append(line[index])
    rating = None
    if index == len(line) - 1:
        rating = schedule_variant(session, line[-1])
        session.line_index = index
        session.variant_complete = True
        session.chosen = ''
        session.reveal_reason = ''
    else:
        session.line_index = index
        reset_question(session)
    if session.mode == 'review' and not session.variant_complete:
        session.timer_started_at = timezone.now()
    return replies, rating


def training_feedback(session):
    if session.variant_complete:
        return 'Вариант завершён. Следующее повторение назначено автоматически.'
    if session.paused:
        return 'Повторение на паузе.'
    if session.reveal_reason == 'timeout':
        return 'Время вышло. Показан ход из курса.'
    if session.reveal_reason == 'attempts':
        return 'Неверный ход. Попытки закончились — показан ход из курса.'
    if session.reveal_reason == 'hint':
        return 'Показан ход из курса. Разберите его и продолжайте вариант.'
    if session.answered:
        return 'Верно.'
    if session.wrong_attempts:
        return 'Неверный ход, попробуйте еще раз.'
    return 'Вспомните следующий ход варианта.'
