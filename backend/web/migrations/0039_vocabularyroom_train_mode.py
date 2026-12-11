from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('web', '0038_vocabulary_treasure')]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AlterField(
                    model_name='vocabularyroom',
                    name='mode',
                    field=models.CharField(
                        choices=[
                            ('sprint', '闪电选义'),
                            ('pairs', '翻牌配对'),
                            ('boss', '协作打怪'),
                            ('puzzle', '释义拼图'),
                            ('battle', '词汇擂台'),
                            ('orbit', '星轨射击'),
                            ('treasure', '迷雾寻宝'),
                            ('train', '词义列车'),
                        ],
                        default='sprint',
                        max_length=10,
                    ),
                ),
            ],
        ),
    ]
