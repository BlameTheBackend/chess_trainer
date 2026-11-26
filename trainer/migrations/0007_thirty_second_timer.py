from django.db import migrations, models


def extend_active_timers(apps, schema_editor):
    Session = apps.get_model('trainer', 'TrainingSession')
    database = schema_editor.connection.alias
    for session in Session.objects.using(database).filter(answered=False, variant_complete=False).iterator():
        if session.cursor < len(session.queue):
            session.time_remaining_ms = min(30000, session.time_remaining_ms + 10000)
            session.save(using=database, update_fields=['time_remaining_ms'])


class Migration(migrations.Migration):
    dependencies = [('trainer', '0006_training_scope')]
    operations = [
        migrations.AlterField(model_name='trainingsession', name='time_remaining_ms',
                              field=models.PositiveIntegerField(default=30000)),
        migrations.RunPython(extend_active_timers, migrations.RunPython.noop),
    ]
