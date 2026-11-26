from datetime import timedelta

from django.db import migrations, models
from django.utils import timezone
from django.utils.dateparse import parse_datetime


INTERVALS = [timedelta(hours=4)] + [timedelta(days=days) for days in (1, 3, 7, 14, 30, 90, 180)]


def migrate_schedule(apps, schema_editor):
    Progress = apps.get_model('trainer', 'Progress')
    Session = apps.get_model('trainer', 'TrainingSession')
    Attempt = apps.get_model('trainer', 'Attempt')
    database = schema_editor.connection.alias
    history = {}
    sessions = {session.pk: session for session in Session.objects.using(database).all()}
    positions = {}
    for attempt in Attempt.objects.using(database).filter(action='continue', rating__isnull=False).order_by('created_at', 'id').iterator():
        session = sessions.get(attempt.session_id)
        index = positions.get(attempt.session_id, 0)
        positions[attempt.session_id] = index + 1
        if session is None or index >= len(session.queue):
            continue
        key = (session.user_id, session.queue[index])
        level, _ = history.get(key, (0, None))
        history[key] = (1 if attempt.rating == 1 else min(level + 1, 8), attempt.created_at)
    now = timezone.now()
    for progress in Progress.objects.using(database).filter(reviews__gt=0, node__depth__gt=0).iterator():
        level, last_reviewed = history.get((progress.user_id, progress.node_id), (min(progress.reviews, 8), None))
        if last_reviewed is None and isinstance(progress.card, dict):
            value = progress.card.get('last_review')
            if isinstance(value, str):
                last_reviewed = parse_datetime(value)
        if last_reviewed and timezone.is_naive(last_reviewed):
            last_reviewed = timezone.make_aware(last_reviewed)
        progress.review_level = level
        progress.last_reviewed_at = last_reviewed
        # Keep overdue work due. Future legacy deadlines are translated from
        # their actual last review; old card data remains available as history.
        if last_reviewed and progress.due > now:
            progress.due = last_reviewed + INTERVALS[level - 1]
        progress.save(using=database, update_fields=['review_level', 'last_reviewed_at', 'due'])


class Migration(migrations.Migration):
    dependencies = [('trainer', '0007_thirty_second_timer')]
    operations = [
        migrations.AddField(model_name='progress', name='review_level', field=models.PositiveSmallIntegerField(default=0)),
        migrations.AddField(model_name='progress', name='last_reviewed_at', field=models.DateTimeField(blank=True, null=True)),
        migrations.RunPython(migrate_schedule, migrations.RunPython.noop),
    ]
