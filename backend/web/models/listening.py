import uuid

from django.db import models
from django.utils.timezone import now

from web.models.music import Song
from web.models.user import UserProfile


PLAYBACK_MODES = [('sequence', '顺序播放'), ('shuffle', '随机播放'),
                  ('repeat-all', '列表循环'), ('repeat-one', '单曲循环')]


class ListeningRoom(models.Model):
    owner = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name='listening_rooms')
    name = models.CharField(max_length=100)
    mode = models.CharField(max_length=12, choices=PLAYBACK_MODES, default='repeat-all')
    current_entry = models.ForeignKey('ListeningEntry', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    is_playing = models.BooleanField(default=False)
    position = models.FloatField(default=0)
    position_updated_at = models.DateTimeField(default=now)
    revision = models.PositiveIntegerField(default=1)
    shuffle_pool = models.JSONField(default=list, blank=True)
    playback_history = models.JSONField(default=list, blank=True)
    history_index = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=now)
    updated_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ['-updated_at', '-id']

    def __str__(self):
        return self.name


class ListeningEntry(models.Model):
    room = models.ForeignKey(ListeningRoom, on_delete=models.CASCADE, related_name='entries')
    song = models.ForeignKey(Song, on_delete=models.CASCADE, related_name='listening_entries')
    requested_by = models.ForeignKey(UserProfile, null=True, on_delete=models.SET_NULL, related_name='song_requests')
    request_id = models.UUIDField(default=uuid.uuid4)
    position = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ['position', 'id']
        constraints = [models.UniqueConstraint(fields=['room', 'request_id'], name='unique_listening_request')]


class ListeningMember(models.Model):
    room = models.ForeignKey(ListeningRoom, on_delete=models.CASCADE, related_name='members')
    user = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name='listening_memberships')
    joined_at = models.DateTimeField(default=now)
    last_seen_at = models.DateTimeField(default=now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['room', 'user'], name='unique_listening_member')]
