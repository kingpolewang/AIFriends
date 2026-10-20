from django.db import models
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

class Message(models.Model):
    friend = models.ForeignKey(Friend, on_delete=models.CASCADE)
    user_message = models.TextField(max_length=1000)
    input = models.TextField(max_length=20000)
    output = models.TextField(max_length=20000)
    input_tokens = models.IntegerField(default=0)
    output_tokens = models.IntegerField(default=0)
    #token统计
    total_tokens = models.IntegerField(default=0)
    create_time = models.DateTimeField(default=now)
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
