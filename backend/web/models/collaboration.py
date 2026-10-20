import uuid
from datetime import timedelta
from django.db import models
from django.utils.timezone import now

from web.models.character import Character
from web.models.user import UserProfile


class MultiAgentRoom(models.Model):
    FLOW_CHOICES = [('round_robin', '轮流发言'), ('moderated', '主持人串联'), ('free', '自由讨论')]
    ORDER_CHOICES = [('configured', '按配置顺序'), ('round_robin', '循环轮换'), ('random', '随机发言')]
    owner = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name='multi_agent_rooms')
    name = models.CharField(max_length=100)
    topic = models.CharField(max_length=500, blank=True, default='')
    system_prompt = models.TextField(max_length=20000, blank=True, default='')
    model_name = models.CharField(max_length=80, default='deepseek-chat')
    agent_count = models.PositiveSmallIntegerField(default=2)
    interval_seconds = models.PositiveSmallIntegerField(default=0)
    flow_mode = models.CharField(max_length=20, choices=FLOW_CHOICES, default='round_robin')
    turn_order = models.CharField(max_length=20, choices=ORDER_CHOICES, default='configured')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=now)
    updated_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ['-updated_at']


class MultiAgentParticipant(models.Model):
    room = models.ForeignKey(MultiAgentRoom, on_delete=models.CASCADE, related_name='participants')
    character = models.ForeignKey(Character, on_delete=models.SET_NULL, null=True, blank=True, related_name='multi_agent_participants')
    display_name = models.CharField(max_length=100)
    model_name = models.CharField(max_length=80, blank=True, default='')
    api_base = models.URLField(max_length=500, blank=True, default='', help_text='可选，留空使用系统 API_BASE')
    api_key = models.TextField(max_length=500, blank=True, default='', help_text='可选，后台保存，不会返回给前端')
    use_system_api = models.BooleanField(default=True, help_text='使用系统 API_KEY/API_BASE')
    system_prompt = models.TextField(max_length=10000, blank=True, default='')
    order_number = models.PositiveSmallIntegerField(default=0)
    enabled = models.BooleanField(default=True)

    class Meta:
        ordering = ['order_number', 'id']


def run_lease_expiry():
    return now() + timedelta(seconds=120)


class MultiAgentRun(models.Model):
    STATUS_CHOICES = [('running', '讨论中'), ('paused', '已暂停'), ('stopped', '已打断'), ('completed', '已完成')]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    room = models.ForeignKey(MultiAgentRoom, on_delete=models.CASCADE, related_name='runs')
    initiator = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name='multi_agent_runs')
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='running')
    current_speaker = models.CharField(max_length=100, blank=True, default='')
    created_at = models.DateTimeField(default=now)
    updated_at = models.DateTimeField(default=now)
    lease_expires_at = models.DateTimeField(default=run_lease_expiry)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [models.UniqueConstraint(fields=['room'], condition=models.Q(status__in=['running', 'paused']), name='one_active_multi_agent_run')]


class MultiAgentMessage(models.Model):
    SPEAKER_CHOICES = [('human', '用户'), ('agent', 'Agent'), ('system', '系统')]
    room = models.ForeignKey(MultiAgentRoom, on_delete=models.CASCADE, related_name='messages')
    participant = models.ForeignKey(MultiAgentParticipant, on_delete=models.SET_NULL, null=True, blank=True)
    speaker_type = models.CharField(max_length=10, choices=SPEAKER_CHOICES, default='human')
    speaker_name = models.CharField(max_length=100)
    content = models.TextField(max_length=20000)
    turn_number = models.PositiveIntegerField(default=0)
    run = models.ForeignKey(MultiAgentRun, on_delete=models.SET_NULL, null=True, blank=True, related_name='messages')
    status = models.CharField(max_length=12, default='completed', choices=[('streaming', '正在输出'), ('completed', '已完成'), ('interrupted', '已打断'), ('failed', '调用失败')])
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ['created_at', 'id']


class ChatRoom(models.Model):
    owner = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name='chat_rooms')
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=300, blank=True, default='')
    is_public = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=now)
    last_message_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ['-last_message_at']


class ChatRoomMember(models.Model):
    room = models.ForeignKey(ChatRoom, on_delete=models.CASCADE, related_name='members')
    user = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name='joined_chat_rooms')
    nickname = models.CharField(max_length=100, blank=True, default='')
    joined_at = models.DateTimeField(default=now)
    last_seen_at = models.DateTimeField(default=now)
    last_read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['room', 'user'], name='unique_chat_room_member')]


class ChatRoomMessage(models.Model):
    TYPE_CHOICES = [('text', '文字'), ('emoji', '表情')]
    room = models.ForeignKey(ChatRoom, on_delete=models.CASCADE, related_name='messages')
    sender = models.ForeignKey(UserProfile, on_delete=models.SET_NULL, null=True, blank=True)
    content = models.TextField(max_length=2000)
    message_type = models.CharField(max_length=10, choices=TYPE_CHOICES, default='text')
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ['created_at', 'id']
