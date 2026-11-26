from django.db import migrations, models
from django.utils import timezone


def convert_to_variants(apps, schema_editor):
    """Carry old move schedules into complete lines without dropping history."""
    Repertoire = apps.get_model('trainer', 'Repertoire')
    Node = apps.get_model('trainer', 'Node')
    Progress = apps.get_model('trainer', 'Progress')
    TrainingSession = apps.get_model('trainer', 'TrainingSession')
    database = schema_editor.connection.alias
    now = timezone.now()
    for rep in Repertoire.objects.using(database).all().iterator():
        nodes = {n.pk: n for n in Node.objects.using(database).filter(chapter__repertoire=rep)}
        children = {}
        for node in nodes.values():
            children.setdefault(node.parent_id, []).append(node.pk)
        old = {p.node_id: p for p in Progress.objects.using(database).filter(user_id=rep.owner_id, node_id__in=nodes)}
        cards = []
        stack = [(root, False, None, None) for root in reversed(children.get(None, []))]
        while stack:
            node_id, trainable, reviews, earliest = stack.pop()
            node = nodes[node_id]
            descendants = children.get(node_id, [])
            if descendants and node.fen.split()[1] == ('w' if rep.color == 'white' else 'b'):
                trainable = True
                previous = old.get(node_id)
                reviews = min(reviews, previous.reviews if previous else 0) if reviews is not None else (previous.reviews if previous else 0)
                if previous and (earliest is None or previous.due < earliest.due):
                    earliest = previous
            if descendants:
                stack.extend((child, trainable, reviews, earliest) for child in reversed(descendants))
            elif trainable:
                cards.append(Progress(user_id=rep.owner_id, node_id=node_id,
                    reviews=reviews or 0, due=earliest.due if earliest else now,
                    card=earliest.card if earliest and reviews else {}))
        Progress.objects.using(database).filter(user_id=rep.owner_id, node_id__in=nodes).delete()
        Progress.objects.using(database).bulk_create(cards, batch_size=500)
        playable = {card.node_id for card in cards}
        for session in TrainingSession.objects.using(database).filter(repertoire=rep).iterator():
            done = session.cursor >= len(session.queue)
            pending = session.queue if done else session.queue[session.cursor:]
            queue, visited = [], set()
            for old_id in pending:
                stack = [old_id]
                while stack:
                    node_id = stack.pop()
                    if node_id in visited:
                        continue
                    visited.add(node_id)
                    if node_id in playable:
                        queue.append(node_id)
                    else:
                        stack.extend(reversed(children.get(node_id, [])))
            session.queue = queue
            session.cursor = len(queue) if done else 0
            session.line_index = 0
            if queue and not done:
                root = nodes[queue[0]]
                while root.parent_id:
                    root = nodes[root.parent_id]
                session.line_index = int(root.fen.split()[1] != ('w' if rep.color == 'white' else 'b'))
            session.answered = session.failed = session.paused = False
            session.chosen = session.reveal_reason = ''
            session.wrong_attempts = 0
            session.time_remaining_ms = 20000
            session.timer_started_at = None
            session.revision += 1
            session.save(using=database)


class Migration(migrations.Migration):
    dependencies = [('trainer', '0003_training_clock')]
    operations = [
        migrations.AddField(model_name='trainingsession', name='line_index',
                            field=models.PositiveIntegerField(default=0)),
        migrations.RunPython(convert_to_variants),
    ]
