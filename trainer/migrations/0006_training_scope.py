import django.db.models.deletion
from django.db import migrations, models


def infer_scope(apps, schema_editor):
    Session = apps.get_model('trainer', 'TrainingSession')
    Node = apps.get_model('trainer', 'Node')
    database = schema_editor.connection.alias
    for session in Session.objects.using(database).all().iterator():
        chapters = list(Node.objects.using(database).filter(pk__in=session.queue,
            chapter__repertoire_id=session.repertoire_id).order_by().values_list('chapter_id', flat=True).distinct()[:2])
        if len(chapters) == 1:
            session.scope_chapter_id = chapters[0]
            session.save(using=database, update_fields=['scope_chapter'])


class Migration(migrations.Migration):
    dependencies = [('trainer', '0005_variant_completion')]
    operations = [
        migrations.AddField(model_name='trainingsession', name='scope_chapter',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE,
                                    related_name='+', to='trainer.chapter')),
        migrations.RunPython(infer_scope, migrations.RunPython.noop),
    ]
