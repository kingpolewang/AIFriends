import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('web', '0009_voice_character_voice')]
    operations = [
        migrations.CreateModel(
            name='Song',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title', models.CharField(max_length=120)),
                ('artist', models.CharField(blank=True, default='未知艺术家', max_length=120)),
                ('album', models.CharField(blank=True, default='', max_length=120)),
                ('genre', models.CharField(blank=True, default='', max_length=40)),
                ('audio', models.FileField(upload_to='web.models.music.song_audio_upload_to')),
                ('cover', models.ImageField(blank=True, null=True, upload_to='web.models.music.song_cover_upload_to')),
                ('duration', models.PositiveIntegerField(default=0, help_text='时长，单位秒')),
                ('play_count', models.PositiveIntegerField(default=0)),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('updated_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('uploader', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='songs', to='web.userprofile')),
            ],
            options={'db_table': 'web_music_song', 'ordering': ['-created_at'], 'indexes': [models.Index(fields=['title'], name='web_song_title_8a1d2f_idx'), models.Index(fields=['artist'], name='web_song_artist_8ed7a7_idx')]},
        ),
        migrations.CreateModel(
            name='Playlist',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=80)),
                ('description', models.CharField(blank=True, default='', max_length=240)),
                ('cover', models.ImageField(blank=True, null=True, upload_to='music/playlists/')),
                ('is_public', models.BooleanField(default=False)),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('updated_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='playlists', to='web.userprofile')),
            ],
            options={'db_table': 'web_music_playlist', 'ordering': ['-updated_at']},
        ),
        migrations.CreateModel(
            name='PlaylistSong',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('position', models.PositiveIntegerField(default=0)),
                ('added_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('playlist', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='web.playlist')),
                ('song', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='web.song')),
            ],
            options={'db_table': 'web_music_playlist_song', 'ordering': ['position', 'added_at'], 'constraints': [models.UniqueConstraint(fields=('playlist', 'song'), name='unique_playlist_song')]},
        ),
        migrations.AddField(model_name='playlist', name='songs', field=models.ManyToManyField(related_name='playlists', through='web.PlaylistSong', to='web.song')),
    ]
