import uuid
from django.db import models
from django.utils.timezone import now
from web.models.user import UserProfile
from web.models.blog import Blog


class BlogImage(models.Model):
    owner = models.ForeignKey(UserProfile, on_delete=models.CASCADE)
    blog = models.ForeignKey(Blog, null=True, blank=True, on_delete=models.SET_NULL, related_name='uploaded_images')
    draft_id = models.UUIDField(default=uuid.uuid4, db_index=True)
    file = models.FileField(upload_to='blog/content/', max_length=255)
    created_at = models.DateTimeField(default=now)

    def __str__(self):
        return f'{self.owner_id} · {self.file.name}'
