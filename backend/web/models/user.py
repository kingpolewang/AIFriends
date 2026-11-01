from web.models.image_field import URLImageField
import uuid

from django.contrib.auth.models import User
from django.db import models
from django.utils.timezone import now, localtime


def photo_upload_to(instance, filename):
    ext = filename.split('.')[-1]
    filename = f'{uuid.uuid4().hex[:10]}.{ext}'
    return f'user/photos/{instance.user_id}_{filename}'


def background_upload_to(instance, filename):
    ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else 'jpg'
    return f'user/backgrounds/{instance.user_id}_{uuid.uuid4().hex[:12]}.{ext}'

# Django 会自动为这个模型添加一个名为id的主键字段，等价于你手动写了id = models.AutoField(primary_key=True)
class UserProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)         #int
    photo = URLImageField(default='user/photos/default.png', upload_to=photo_upload_to)
    profile = models.TextField(default='谢谢你的关注', max_length=500)
    theme_style = models.PositiveSmallIntegerField(default=1, choices=[(i, f'风格{i}') for i in range(1, 7)])
    font_family = models.CharField(max_length=40, default='Noto Sans SC')
    background_opacity = models.PositiveSmallIntegerField(default=30)
    background_image = URLImageField(upload_to=background_upload_to, blank=True, null=True)
    can_configure_multi_agent = models.BooleanField(default=False, help_text='允许配置多 Agent 聊天室')
    create_time = models.DateTimeField(default=now)
    update_time = models.DateTimeField(default=now)

    def __str__(self):
        return f'{self.user.username} - {localtime(self.create_time).strftime('%Y-%m-%d %H:%M:%S')}'
