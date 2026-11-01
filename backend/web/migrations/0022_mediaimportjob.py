import uuid
import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('web', '0021_blog_is_public')]
    operations = [migrations.CreateModel(name='MediaImportJob', fields=[
        ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
        ('source_url', models.URLField(max_length=4096)), ('cover_url', models.URLField(blank=True, max_length=4096)),
        ('title', models.CharField(blank=True, max_length=120)), ('artist', models.CharField(blank=True, max_length=120)),
        ('album', models.CharField(blank=True, max_length=120)), ('genre', models.CharField(blank=True, max_length=40)),
        ('status', models.CharField(choices=[('queued', '等待处理'), ('analyzing', '解析视频'), ('downloading', '下载音频'), ('converting', '转换 MP3'), ('succeeded', '已加入音乐'), ('failed', '失败'), ('cancelled', '已取消')], default='queued', max_length=16)),
        ('progress', models.PositiveSmallIntegerField(default=0)), ('downloaded_bytes', models.BigIntegerField(default=0)), ('total_bytes', models.BigIntegerField(default=0)),
        ('eta_seconds', models.PositiveIntegerField(blank=True, null=True)), ('message', models.CharField(default='等待处理', max_length=300)),
        ('cancel_requested', models.BooleanField(default=False)), ('run_token', models.UUIDField(blank=True, editable=False, null=True)),
        ('lease_expires_at', models.DateTimeField(blank=True, null=True)),
        ('created_at', models.DateTimeField(default=django.utils.timezone.now)), ('updated_at', models.DateTimeField(default=django.utils.timezone.now)),
        ('finished_at', models.DateTimeField(blank=True, null=True)),
        ('owner', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='media_imports', to='web.userprofile')),
        ('song', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='import_jobs', to='web.song')),
    ], options={'ordering': ['-created_at'], 'indexes': [models.Index(fields=['owner', '-created_at'], name='media_import_owner_created'), models.Index(fields=['status', 'created_at'], name='media_import_queue')]})]
