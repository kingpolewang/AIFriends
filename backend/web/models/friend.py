from django.db import models
from django.db.models import Q
from django.utils.timezone import now, localtime

from web.models.character import Character
from web.models.user import UserProfile


class Friend(models.Model):
    me = models.ForeignKey(UserProfile, on_delete=models.CASCADE)
    character = models.ForeignKey(Character, on_delete=models.CASCADE)
    # 短期记忆
    memory = models.TextField(default='',max_length=5000,blank=True,null=True)
    create_time = models.DateTimeField(default=now)
    update_time = models.DateTimeField(default=now)
    def __str__(self):
        return f"{self.character.name} - {self.me.user.username} - {localtime(self.create_time).strftime('%Y-%m-%d %H:%M:%S')}"

class VoiceCall(models.Model):
    STATUS_CHOICES = [('connecting', '连接中'), ('active', '通话中'), ('ended', '已结束'), ('failed', '异常结束')]
    friend = models.ForeignKey(Friend, on_delete=models.CASCADE, related_name='voice_calls')
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='connecting', db_index=True)
    model_name = models.CharField(max_length=100, blank=True)
    voice_name = models.CharField(max_length=100, blank=True, default='')
    started_at = models.DateTimeField(default=now, db_index=True)
    connected_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    duration_seconds = models.PositiveIntegerField(default=0)
    transcript_summary = models.TextField(blank=True, default='')
    performance = models.JSONField(default=dict, blank=True)
    consent_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ['-started_at', '-id']
        indexes = [models.Index(fields=['friend', '-started_at'], name='friend_voice_recent_idx')]

    def __str__(self):
        return f'{self.friend.character.name} · {self.started_at:%Y-%m-%d %H:%M}'

class Message(models.Model):
    SOURCE_CHOICES = [('text', '文字'), ('voice', '实时语音')]
    friend = models.ForeignKey(Friend, on_delete=models.CASCADE)
    source = models.CharField(max_length=8, choices=SOURCE_CHOICES, default='text', db_index=True)
    voice_call = models.ForeignKey(VoiceCall, on_delete=models.CASCADE, null=True, blank=True, related_name='messages')
    voice_turn_index = models.PositiveIntegerField(null=True, blank=True)
    user_message = models.TextField(max_length=1000)
    input = models.TextField(max_length=20000)
    output = models.TextField(max_length=20000)
    input_tokens = models.IntegerField(default=0)
    output_tokens = models.IntegerField(default=0)
    #token统计
    total_tokens = models.IntegerField(default=0)
    create_time = models.DateTimeField(default=now)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['voice_call', 'voice_turn_index'],
                condition=Q(voice_call__isnull=False),
                name='unique_friend_voice_call_turn',
            ),
        ]

    def __str__(self):
        return f"{self.friend.me.user.username} - {self.friend.character.name} - {self.user_message[:30]} - {localtime(self.create_time).strftime('%Y-%m-%d %H:%M:%S')}"

# 系统提示词
class SystemPrompt(models.Model):
    title=models.CharField(max_length=100)
    # 用于排序
    order_number=models.IntegerField(default=0)
    prompt=models.TextField(max_length=20000)
    create_time = models.DateTimeField(default=now)
    update_time = models.DateTimeField(default=now)
    def __str__(self):
        return f"{self.title} - {self.order_number} - {self.prompt[:50]} - {localtime(self.create_time).strftime('%Y-%m-%d %H:%M:%S')}"
