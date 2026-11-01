import uuid
from django.db import models
from django.utils.timezone import now
from web.models.user import UserProfile
from web.models.image_field import URLImageField


def movie_upload_path(instance, filename):
    return f'cinema/videos/{instance.owner.user_id}/{uuid.uuid4().hex}.{filename.rsplit(".", 1)[-1].lower()}'


class Movie(models.Model):
    owner = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name='movies')
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True, max_length=10000)
    category = models.CharField(max_length=40, default='其他')
    source_type = models.CharField(max_length=10, default='auto', choices=[('auto','自动识别'),('page','视频网页'),('native','原生视频'),('hls','HLS'),('dash','MPEG-DASH'),('flv','HTTP-FLV'),('mpegts','MPEG-TS')])
    source_url = models.URLField(max_length=4096, blank=True)
    video = models.FileField(upload_to=movie_upload_path, blank=True, max_length=255)
    cover = URLImageField(upload_to='cinema/covers/', blank=True)
    duration = models.PositiveIntegerField(default=0)
    is_public = models.BooleanField(default=True)
    play_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=now)

    def __str__(self):
        return self.title


class MoviePreference(models.Model):
    user = models.ForeignKey(UserProfile, on_delete=models.CASCADE)
    movie = models.ForeignKey(Movie, on_delete=models.CASCADE)
    position = models.FloatField(default=0)
    favorite = models.BooleanField(default=False)
    updated_at = models.DateTimeField(default=now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'movie'], name='unique_movie_preference')]


class CinemaRoom(models.Model):
    owner = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name='cinema_rooms')
    name = models.CharField(max_length=100)
    movie = models.ForeignKey(Movie, null=True, blank=True, on_delete=models.SET_NULL)
    allow_control = models.BooleanField(default=False)
    is_playing = models.BooleanField(default=False)
    position = models.FloatField(default=0)
    playback_rate = models.FloatField(default=1)
    position_updated_at = models.DateTimeField(default=now)
    revision = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(default=now)

    def __str__(self):
        return self.name


class CinemaMember(models.Model):
    room = models.ForeignKey(CinemaRoom, on_delete=models.CASCADE, related_name='members')
    user = models.ForeignKey(UserProfile, on_delete=models.CASCADE)
    last_seen_at = models.DateTimeField(default=now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['room', 'user'], name='unique_cinema_member')]


class CinemaMessage(models.Model):
    room = models.ForeignKey(CinemaRoom, on_delete=models.CASCADE, related_name='messages')
    user = models.ForeignKey(UserProfile, null=True, on_delete=models.SET_NULL)
    text = models.CharField(max_length=1000)
    request_id = models.UUIDField(default=uuid.uuid4)
    created_at = models.DateTimeField(default=now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['room', 'request_id'], name='unique_cinema_message')]
