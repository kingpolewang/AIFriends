import io
import json
import os
import shutil
import socket
import tempfile
import time
import uuid
import wave
from datetime import timedelta
from email.message import Message
from pathlib import Path
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, SimpleTestCase, override_settings
from django.utils.timezone import now
from PIL import Image
from rest_framework.test import APIRequestFactory, force_authenticate

from web.models.media_import import MediaImportJob
from web.models.music import Song
from web.models.user import UserProfile
from web.services.remote_media import RemoteMediaError, image_from_url, open_public_url, public_target
from web.services.video_audio_import import ImportCancelled, JobController, cleanup_abandoned_downloads, probe_audio, process_next_import, protected_youtube_dl
from web.views.media_imports import MediaImportDetailView, MediaImportListView
from web.views.remote_images import ImageFromURLView


class FakeHTTP(io.BytesIO):
    def __init__(self, body=b'body', status=200, headers=None):
        super().__init__(body)
        self.status, self.reason = status, 'test'
        self.headers = Message()
        for key, value in (headers or {}).items():
            self.headers[key] = value

    def info(self):
        return self.headers


class RemoteMediaTests(SimpleTestCase):
    def test_rejects_private_reserved_multicast_ports_and_credential_urls(self):
        for url in ['file:///etc/passwd', 'http://127.0.0.1/x', 'http://169.254.169.254/latest', 'http://[::1]/',
                    'http://224.0.0.1/', 'https://user:pass@example.com/a.png', 'https://example.com:8000/a', 'https://example.com/\r\nHeader:secret']:
            with self.subTest(url=url), self.assertRaises(RemoteMediaError):
                public_target(url, resolve=False)

    def test_all_dns_answers_must_be_public_and_connection_is_pinned(self):
        dns = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 443))]
        connection = Mock(); connection.getresponse.return_value = FakeHTTP(b'public')
        with patch('web.services.remote_media.socket.getaddrinfo', return_value=dns), patch('web.services.remote_media.http.client.HTTPSConnection', return_value=connection) as factory:
            with open_public_url('https://images.example/a.png') as response:
                self.assertEqual(response.read(), b'public')
                with patch('web.services.remote_media.socket.create_connection') as connect:
                    connection._create_connection(('rebound.example', 443), timeout=2)
                    connect.assert_called_once_with(('93.184.216.34', 443), timeout=2)
            self.assertEqual(factory.call_args.args[0], 'images.example')  # TLS SNI stays the hostname
        with patch('web.services.remote_media.socket.getaddrinfo', return_value=dns + [(2, 1, 6, '', ('10.0.0.1', 443))]), self.assertRaises(RemoteMediaError):
            public_target('https://mixed.example/image.png')

    def test_redirect_cannot_enter_private_network_and_is_closed(self):
        dns = [(2, 1, 6, '', ('93.184.216.34', 443))]
        response = FakeHTTP(status=302, headers={'Location': 'http://127.0.0.1/private'})
        connection = Mock(); connection.getresponse.return_value = response
        with patch('web.services.remote_media.socket.getaddrinfo', return_value=dns), patch('web.services.remote_media.http.client.HTTPSConnection', return_value=connection), self.assertRaises(RemoteMediaError):
            open_public_url('https://public.example/x')
        self.assertTrue(response.closed); connection.close.assert_called()

    def test_oversize_body_is_rejected_without_content_length(self):
        connection = Mock(); connection.getresponse.return_value = FakeHTTP(b'x' * 11)
        with patch('web.services.remote_media.socket.getaddrinfo', return_value=[(2, 1, 6, '', ('93.184.216.34', 443))]), patch('web.services.remote_media.http.client.HTTPSConnection', return_value=connection):
            with open_public_url('https://public.example/x', limit=10) as response, self.assertRaises(RemoteMediaError):
                response.read()
        connection.close.assert_called()

    def test_images_are_validated_and_animations_preserved(self):
        image = io.BytesIO(); Image.new('RGB', (8, 8), 'blue').save(image, 'PNG')
        with patch('web.services.remote_media.open_public_url', return_value=FakeHTTP(image.getvalue())):
            file = image_from_url('https://public.example/picture')
        self.assertEqual(file.content_type, 'image/png')
        self.assertEqual(Image.open(file).size, (8, 8))
        gif = io.BytesIO(); first = Image.new('RGB', (4,4), 'red'); first.save(gif, 'GIF', save_all=True, append_images=[Image.new('RGB',(4,4),'blue')], duration=100, loop=0)
        with patch('web.services.remote_media.open_public_url', return_value=FakeHTTP(gif.getvalue())):
            self.assertEqual(Image.open(image_from_url('https://public.example/a')).n_frames, 2)
        with patch('web.services.remote_media.open_public_url', return_value=FakeHTTP(b'<svg onload="alert(1)"></svg>')), self.assertRaises(RemoteMediaError):
            image_from_url('https://public.example/not-image')

    def test_ytdlp_uses_only_protected_handler(self):
        with protected_youtube_dl({'quiet': True, 'proxy': '', 'cachedir': False}, Mock()) as downloader:
            self.assertEqual(list(downloader._request_director.handlers), ['PublicOnly'])
            raw = FakeHTTP(b'{"ok":true}'); raw.url = 'https://example.com/api'
            with patch('web.services.video_audio_import.open_public_url', return_value=raw) as fetch:
                response = downloader.urlopen('https://example.com/api')
                self.assertEqual(response.read(), b'{"ok":true}')
                self.assertEqual(fetch.call_args.kwargs['method'], 'GET')


class MediaImportTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('import-owner')
        self.other = User.objects.create_user('other')
        self.profile = UserProfile.objects.create(user=self.user)
        self.factory = APIRequestFactory()
        self.test_root = Path(__file__).resolve().parents[2] / '.tmp-media-tests'
        self.test_root.mkdir(exist_ok=True)
        self.folder = tempfile.TemporaryDirectory(dir=self.test_root)
        self.override = override_settings(MEDIA_ROOT=str(Path(self.folder.name) / 'media'), MEDIA_IMPORT_WORK_DIR=str(Path(self.folder.name) / 'work'),
                                          MEDIA_IMPORT_PRIVATE_DIR=str(Path(self.folder.name) / 'private'))
        self.override.enable()

    def tearDown(self):
        self.assertEqual(Path(self.folder.name).resolve().parent, self.test_root.resolve())
        self.override.disable(); self.folder.cleanup()

    def call(self, view, data=None, method='get', user=None, **kwargs):
        request = getattr(self.factory, method)('/api/media/', data or {}, format='json')
        force_authenticate(request, user=user or self.user)
        return view.as_view()(request, **kwargs)

    def create(self):
        return MediaImportJob.objects.create(owner=self.profile, source_url='https://www.bilibili.com/video/test')

    def test_job_creation_is_idempotent_bounded_and_private(self):
        data = {'url':'https://www.bilibili.com/video/test', 'request_id':str(uuid.uuid4())}
        first = self.call(MediaImportListView, data, 'post')
        second = self.call(MediaImportListView, data, 'post')
        self.assertEqual(first.data['job']['id'], second.data['job']['id']); self.assertEqual(MediaImportJob.objects.count(), 1)
        self.assertEqual(self.call(MediaImportListView, user=self.other).data['jobs'], [])
        self.assertEqual(self.call(MediaImportDetailView, user=self.other, job_id=first.data['job']['id']).status_code, 404)
        self.create()
        self.assertEqual(self.call(MediaImportListView, {'url':data['url']}, 'post').status_code, 409)
        self.assertEqual(self.call(MediaImportListView, {'url':'file:///private'}, 'post').status_code, 400)
        for _ in range(22):
            MediaImportJob.objects.create(owner=self.profile, source_url=data['url'], status='cancelled')
        visible = self.call(MediaImportListView).data['jobs']
        self.assertEqual(len(visible), 20)
        self.assertEqual(sum(item['status'] == 'queued' for item in visible[:2]), 2)

    def test_queued_cancel_is_not_claimed_and_does_not_create_files(self):
        job = self.create()
        self.assertEqual(self.call(MediaImportDetailView, method='delete', job_id=job.id).data['job']['status'], 'cancelled')
        self.assertFalse(process_next_import())
        output = io.StringIO()
        call_command('run_media_imports', once=True, stdout=output)
        self.assertIn('视频音频导入服务已启动', output.getvalue())
        self.assertFalse(Song.objects.exists()); self.assertEqual(list(Path(self.folder.name).rglob('*')), [])

    def test_expired_worker_job_can_no_longer_commit(self):
        job = self.create(); job.status = 'downloading'; job.run_token = uuid.uuid4(); job.lease_expires_at = now()-timedelta(seconds=1); job.save()
        self.assertFalse(process_next_import())
        with self.assertRaises(ImportCancelled):
            JobController(job).check(force=True)
        job.refresh_from_db(); self.assertEqual(job.status,'failed')

    def downloader(self, fixture, options, controller):
        class Downloader:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def extract_info(self, url, download=False): return {'title':'从视频导入', 'uploader':'视频作者', 'duration':1}
            def process_ie_result(self, info, download=True):
                destination = Path(options['outtmpl'].replace('%(ext)s','wav'))
                shutil.copyfile(fixture, destination)
                options['progress_hooks'][0]({'downloaded_bytes':destination.stat().st_size,'total_bytes':destination.stat().st_size})
        return Downloader()

    def test_full_pipeline_uses_real_ffmpeg_and_creates_owned_song_after_conversion(self):
        if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
            self.skipTest('FFmpeg/ffprobe are required for the conversion integration test')
        fixture = Path(self.folder.name)/'source.wav'
        with wave.open(str(fixture), 'wb') as wav:
            wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(22050); wav.writeframes(b'\x00\x00'*22050)
        job = self.create(); temporary = []
        def fake_download(options, controller):
            temporary.append(Path(options['outtmpl']).parent)
            return self.downloader(fixture, options, controller)
        with patch('web.services.video_audio_import.public_target'), patch('web.services.video_audio_import.protected_youtube_dl', side_effect=fake_download):
            self.assertTrue(process_next_import())
        job.refresh_from_db()
        self.assertEqual(job.status,'succeeded', job.message)
        song = Song.objects.get(); self.assertEqual(song.uploader,self.profile); self.assertEqual(song.duration,1)
        self.assertEqual(song.title,'从视频导入'); self.assertEqual(song.artist,'视频作者'); self.assertTrue(song.audio.name.endswith('.mp3'))
        self.assertTrue(Path(song.audio.path).is_file()); self.assertEqual(job.song_id,song.id)
        self.assertTrue(all(not path.exists() for path in temporary))

    def test_failed_download_cleans_working_directory_and_has_no_song(self):
        job = self.create(); folders = []
        def fail(options, controller):
            folders.append(Path(options['outtmpl']).parent)
            raise RemoteMediaError('下载失败')
        with patch('web.services.video_audio_import.executable', return_value='ffmpeg'), patch('web.services.video_audio_import.public_target'), patch('web.services.video_audio_import.protected_youtube_dl', side_effect=fail):
            process_next_import()
        job.refresh_from_db(); self.assertEqual(job.status,'failed'); self.assertFalse(Song.objects.exists())
        self.assertTrue(all(not path.exists() for path in folders))

    def test_cancellation_during_download_cleans_working_directory(self):
        job = self.create(); folders = []
        def cancel(options, controller):
            directory = Path(options['outtmpl']).parent; folders.append(directory)
            (directory / 'source.part').write_bytes(b'partial download')
            MediaImportJob.objects.filter(pk=job.id).update(status='cancelled', cancel_requested=True)
            controller.check(force=True)
        with patch('web.services.video_audio_import.executable', return_value='ffmpeg'), patch('web.services.video_audio_import.public_target'), patch('web.services.video_audio_import.protected_youtube_dl', side_effect=cancel):
            process_next_import()
        job.refresh_from_db(); self.assertEqual(job.status, 'cancelled'); self.assertFalse(Song.objects.exists())
        self.assertTrue(all(not path.exists() for path in folders))

    def test_ffprobe_rejects_playlists_that_could_read_other_local_files(self):
        if not shutil.which('ffprobe'):
            self.skipTest('ffprobe is required')
        playlist = Path(self.folder.name) / 'source.mp4'
        playlist.write_text('#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1,\n/etc/passwd\n#EXT-X-ENDLIST\n')
        with self.assertRaises(RemoteMediaError):
            probe_audio(playlist)

    def test_orphan_cleanup_is_bounded_to_old_job_folders(self):
        root = Path(self.folder.name) / 'work'; root.mkdir()
        old = root / 'aifriends-video-old'; old.mkdir(); (old/'partial').write_bytes(b'partial')
        recent = root / 'aifriends-video-recent'; recent.mkdir()
        unrelated = root / 'user-data'; unrelated.mkdir(); (unrelated/'keep').write_bytes(b'keep')
        os.utime(old, (time.time()-7200, time.time()-7200)); os.utime(unrelated, (time.time()-7200,time.time()-7200))
        cleanup_abandoned_downloads()
        self.assertFalse(old.exists()); self.assertTrue(recent.exists()); self.assertTrue((unrelated/'keep').exists())

    def test_image_endpoint_requires_authentication_and_returns_file_not_persistent_media(self):
        anonymous = self.factory.post('/api/media/image-from-url/', {'url':'https://example.com/image.png'}, format='json')
        self.assertIn(ImageFromURLView.as_view()(anonymous).status_code, (401,403))
        png = io.BytesIO(); Image.new('RGB',(4,4)).save(png,'PNG')
        with patch('web.services.remote_media.open_public_url', return_value=FakeHTTP(png.getvalue())):
            response = self.call(ImageFromURLView, {'url':'https://example.com/image.png'},'post')
        self.assertEqual(response.status_code,200); self.assertEqual(response['Content-Type'],'image/png')
        self.assertEqual(response['Cache-Control'],'private, no-store')
        self.assertEqual(list(Path(self.folder.name).rglob('*')), [])
