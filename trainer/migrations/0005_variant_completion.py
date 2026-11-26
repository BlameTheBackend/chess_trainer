from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('trainer', '0004_variant_training')]
    operations = [
        migrations.AddField(model_name='trainingsession', name='variant_complete',
                            field=models.BooleanField(default=False)),
    ]
