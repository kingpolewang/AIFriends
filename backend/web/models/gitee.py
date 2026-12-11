from django.conf import settings
from django.db import models


class GiteeIdentity(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='gitee_identity')
    gitee_id = models.PositiveBigIntegerField(unique=True)
    login = models.CharField(max_length=128, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class GiteeOAuthAttempt(models.Model):
    provider = models.CharField(max_length=16, default='gitee', db_default='gitee')
    state_digest = models.CharField(max_length=64, unique=True)
    browser_digest = models.CharField(max_length=64)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.CASCADE)
    redirect_path = models.CharField(max_length=1024, default='/')
    expires_at = models.DateTimeField(db_index=True)
    used_at = models.DateTimeField(null=True)
