from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('web', '0032_vocabularyroom_arena')]
    operations = [
        migrations.AlterField(model_name='vocabularyroom', name='round_index', field=models.PositiveIntegerField(default=0)),
        migrations.AlterField(model_name='vocabularyanswer', name='round_index', field=models.PositiveIntegerField()),
    ]
