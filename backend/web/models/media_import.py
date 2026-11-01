import uuid

from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils.timezone import now

from web.models.music import Song
from web.models.user import UserProfile


class MediaImportJob(models.Model):
    STATUSES = [('queued', '等待处理'), ('analyzing', '解析视频'), ('downloading', '下载音频'), ('converting', '转换 MP3'),
                ('succeeded', '已加入音乐'), ('failed', '失败'), ('cancelled', '已取消')]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name='media_imports')
    source_url = models.URLField(max_length=4096)
    cover_url = models.URLField(max_length=4096, blank=True)
    cookie_supplied = models.BooleanField(default=False, editable=False)
    cover_uploaded = models.BooleanField(default=False, editable=False)
    cover_as_url = models.BooleanField(default=False)
    error_code = models.CharField(max_length=32, blank=True, editable=False)
    extractor_version = models.CharField(max_length=64, blank=True, editable=False)
    title = models.CharField(max_length=120, blank=True)
    artist = models.CharField(max_length=120, blank=True)
    album = models.CharField(max_length=120, blank=True)
    genre = models.CharField(max_length=40, blank=True)
    status = models.CharField(max_length=16, choices=STATUSES, default='queued')
    progress = models.PositiveSmallIntegerField(default=0)
    downloaded_bytes = models.BigIntegerField(default=0)
    total_bytes = models.BigIntegerField(default=0)
    eta_seconds = models.PositiveIntegerField(null=True, blank=True)
    message = models.CharField(max_length=300, default='等待处理')
    cancel_requested = models.BooleanField(default=False)
    run_token = models.UUIDField(null=True, blank=True, editable=False)
    lease_expires_at = models.DateTimeField(null=True, blank=True)
    song = models.ForeignKey(Song, null=True, blank=True, on_delete=models.SET_NULL, related_name='import_jobs')
    created_at = models.DateTimeField(default=now)
    updated_at = models.DateTimeField(default=now)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['owner', '-created_at'], name='media_import_owner_created'),
                   models.Index(fields=['status', 'created_at'], name='media_import_queue')]

    def __str__(self):
        return f'{self.title or self.id} · {self.get_status_display()}'


@receiver(post_delete, sender=MediaImportJob, dispatch_uid='media-import-private-input-cleanup')
def delete_import_inputs(sender, instance, **kwargs):
    from django.db import transaction
    from web.services.import_inputs import discard_inputs
    job_id = instance.id
    transaction.on_commit(lambda: discard_inputs(job_id))
