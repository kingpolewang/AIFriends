from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('web', '0031_vocabularyroom_puzzle_mode')]
    operations = [
        migrations.AlterField(model_name='vocabularyroom', name='mode', field=models.CharField(
            max_length=10, default='sprint', choices=[('sprint', '闪电选义'), ('pairs', '翻牌配对'),
                ('boss', '协作打怪'), ('puzzle', '释义拼图'), ('battle', '词汇擂台')],
        )),
        migrations.AddField(model_name='vocabularyroom', name='arena', field=models.JSONField(default=dict, blank=True, editable=False)),
    ]
