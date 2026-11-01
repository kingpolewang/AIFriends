from web.models.image_field import URLImageField
import uuid

from django.db import models
from django.utils.timezone import now

from web.models.user import UserProfile


def song_audio_upload_to(instance, filename):
    ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else 'bin'
    return f"music/audio/{instance.uploader.user_id}/{uuid.uuid4().hex}.{ext}"


def song_cover_upload_to(instance, filename):
    ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else 'jpg'
    return f"music/covers/{instance.uploader.user_id}/{uuid.uuid4().hex}.{ext}"


class Song(models.Model):
    uploader = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name='songs')
    title = models.CharField(max_length=120)
    artist = models.CharField(max_length=120, blank=True, default='未知艺术家')
    album = models.CharField(max_length=120, blank=True, default='')
    genre = models.CharField(max_length=40, blank=True, default='')
    lyrics = models.TextField(blank=True, default='', max_length=100000)
    audio = models.FileField(upload_to=song_audio_upload_to)
    cover = URLImageField(upload_to=song_cover_upload_to, blank=True, null=True)
    duration = models.PositiveIntegerField(default=0, help_text='时长，单位秒')
    play_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=now)
    updated_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ['-created_at']
        db_table = 'web_music_song'
        indexes = [
            models.Index(fields=['title'], name='web_song_title_0a3e25_idx'),
            models.Index(fields=['artist'], name='web_song_artist_c61676_idx'),
        ]

    def __str__(self):
        return f'{self.title} - {self.artist}'


class Playlist(models.Model):
    owner = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name='playlists')
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=240, blank=True, default='')
    cover = URLImageField(upload_to='music/playlists/', blank=True, null=True)
    is_public = models.BooleanField(default=False)
    songs = models.ManyToManyField(Song, through='PlaylistSong', related_name='playlists')
    created_at = models.DateTimeField(default=now)
    updated_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ['-updated_at']
        db_table = 'web_music_playlist'


class PlaylistSong(models.Model):
    playlist = models.ForeignKey(Playlist, on_delete=models.CASCADE)
    song = models.ForeignKey(Song, on_delete=models.CASCADE)
    position = models.PositiveIntegerField(default=0)
    added_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ['position', 'added_at']
        db_table = 'web_music_playlist_song'
        constraints = [models.UniqueConstraint(fields=['playlist', 'song'], name='unique_playlist_song')]
