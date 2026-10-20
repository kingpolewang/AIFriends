from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('web', '0020_multiagentmessage_status_multiagentrun_and_more')]
    operations = [
        migrations.AddField(model_name='blog', name='is_public', field=models.BooleanField(default=True, verbose_name='在博客大厅公开展示')),
        migrations.AddIndex(model_name='blog', index=models.Index(fields=['is_public', '-create_time'], name='blog_public_created_idx')),
        migrations.AlterField(model_name='message', name='output', field=models.TextField(max_length=20000)),
    ]
