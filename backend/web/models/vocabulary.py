import uuid
from django.conf import settings
from django.db import models
from django.utils.timezone import now


class VocabularyWord(models.Model):
    term = models.CharField('英文词项', max_length=255, unique=True)
    translation = models.CharField('中文释义', max_length=600)
    category = models.CharField('分类', max_length=40, db_index=True)
    part_of_speech = models.CharField('词性', max_length=40, blank=True)
    hint = models.TextField('翻译提示', blank=True)
    example = models.TextField('英文例句', blank=True)
    example_translation = models.TextField('例句译文', blank=True)
    active = models.BooleanField('启用', default=True)

    class Meta:
        verbose_name = '六级词项'
        verbose_name_plural = verbose_name
        ordering = ['id']

    def __str__(self):
        return self.term


class VocabularyProgress(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    word = models.ForeignKey(VocabularyWord, on_delete=models.CASCADE)
    attempts = models.PositiveIntegerField(default=0)
    correct = models.PositiveIntegerField(default=0)
    mistakes = models.PositiveIntegerField(default=0)
    box = models.PositiveSmallIntegerField('记忆等级', default=0)
    favorite = models.BooleanField('收藏', default=False)
    due_at = models.DateTimeField(default=now, db_index=True)
    updated_at = models.DateTimeField(default=now)

    class Meta:
        verbose_name = '词汇学习记录'
        verbose_name_plural = verbose_name
        constraints = [models.UniqueConstraint(fields=['user', 'word'], name='unique_vocabulary_progress')]


class VocabularyRoom(models.Model):
    MODES = [
        ('sprint', '闪电选义'),
        ('pairs', '翻牌配对'),
        ('boss', '协作打怪'),
        ('puzzle', '释义拼图'),
        ('battle', '词汇擂台'),
        ('orbit', '星轨射击'),
        ('treasure', '迷雾寻宝'),
        ('train', '词义列车'),
    ]
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    code = models.CharField(max_length=8, unique=True)
    name = models.CharField(max_length=80)
    mode = models.CharField(max_length=10, choices=MODES, default='sprint')
    category = models.CharField(max_length=40, blank=True)
    rounds = models.PositiveSmallIntegerField(default=10)
    seconds = models.PositiveSmallIntegerField(default=25)
    is_public = models.BooleanField(default=True)
    state = models.CharField(max_length=10, default='waiting', choices=[('waiting','等待'),('playing','游戏中'),('finished','已结束')])
    game_id = models.UUIDField(default=uuid.uuid4)
    deck = models.JSONField(default=list, blank=True)
    arena = models.JSONField(default=dict, blank=True, editable=False)
    round_index = models.PositiveIntegerField(default=0)
    round_started_at = models.DateTimeField(null=True, blank=True)
    reveal_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)
    player_count = models.PositiveSmallIntegerField(default=1)
    created_at = models.DateTimeField(default=now)
    updated_at = models.DateTimeField(default=now, db_index=True)

    class Meta:
        verbose_name = '词汇游戏房间'
        verbose_name_plural = verbose_name

    def __str__(self):
        return f'{self.name} ({self.code})'


class VocabularyMember(models.Model):
    room = models.ForeignKey(VocabularyRoom, on_delete=models.CASCADE, related_name='members')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    ready = models.BooleanField(default=False)
    active = models.BooleanField(default=True)
    score = models.PositiveIntegerField(default=0)
    combo = models.PositiveSmallIntegerField(default=0)
    last_seen_at = models.DateTimeField(default=now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['room', 'user'], name='unique_vocabulary_member')]


class VocabularyAnswer(models.Model):
    room = models.ForeignKey(VocabularyRoom, on_delete=models.CASCADE, related_name='answers')
    game_id = models.UUIDField()
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    round_index = models.PositiveIntegerField()
    word = models.ForeignKey(VocabularyWord, on_delete=models.PROTECT)
    choice_id = models.PositiveIntegerField(null=True, blank=True)
    correct = models.BooleanField(default=False)
    points = models.PositiveSmallIntegerField(default=0)
    adventure_path = models.CharField(max_length=6, blank=True, null=True, choices=[
        ('supply', '补给'), ('trail', '寻宝'), ('deep', '深探'),
    ])
    created_at = models.DateTimeField(default=now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['room','game_id','user','round_index','word'], name='unique_vocabulary_answer')]
