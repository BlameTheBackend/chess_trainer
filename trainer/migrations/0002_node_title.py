from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('trainer', '0001_initial')]
    operations = [migrations.AddField(model_name='node', name='title', field=models.CharField(blank=True, max_length=200))]
