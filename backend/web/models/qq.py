from django.conf import settings
from django.db import models


class QQIdentity(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='qq_identity')
    app_id = models.CharField(max_length=32)
    openid = models.CharField(max_length=128)
    login = models.CharField(max_length=128, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('app_id', 'openid'), name='unique_qq_app_openid')]
