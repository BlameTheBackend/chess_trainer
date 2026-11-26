from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('trainer', '0002_node_title')]
    operations = [
        migrations.AddField(model_name='trainingsession', name='time_remaining_ms', field=models.PositiveIntegerField(default=20000)),
        migrations.AddField(model_name='trainingsession', name='timer_started_at', field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name='trainingsession', name='paused', field=models.BooleanField(default=False)),
        migrations.AddField(model_name='trainingsession', name='wrong_attempts', field=models.PositiveSmallIntegerField(default=0)),
        migrations.AddField(model_name='trainingsession', name='reveal_reason', field=models.CharField(blank=True, max_length=12)),
    ]
