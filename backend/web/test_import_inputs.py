import io
import json
import os
import shutil
import tempfile
import time
import uuid
import wave
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils.timezone import now
from PIL import Image
from rest_framework.test import APIRequestFactory, force_authenticate

from web.models.media_import import MediaImportJob
from web.models.music import Song
from web.models.user import UserProfile
from web.services.import_inputs import (cleanup_private_inputs, cookie_cipher, input_directory,
    normalize_cookies, private_root, read_cookies, read_cover, store_inputs)
from web.services.remote_media import RemoteMediaError, image_from_bytes
from web.services.video_audio_import import import_error_message, process_next_import, protected_youtube_dl
from web.views.media_imports import MediaImportDetailView, MediaImportListView


def cookies(value='fixture-session-not-a-real-login', domain='.bilibili.com', expiry='4102444800'):
    return f'# Netscape HTTP Cookie File\n{domain}\tTRUE\t/\tTRUE\t{expiry}\tSESSDATA\t{value}\n'


def png():
    result = io.BytesIO(); Image.new('RGB', (12, 12), 'blue').save(result, 'PNG')
    return result.getvalue()


class CookieValidationTests(SimpleTestCase):
    def test_session_expiry_httponly_and_related_bilibili_domains(self):
        data = normalize_cookies(cookies(domain='#HttpOnly_.bilibili.com', expiry='0'), 'https://b23.tv/example')
        self.assertIn(b'#HttpOnly_', data)
        self.assertIn(b'\t0\t', data)
        self.assertTrue(normalize_cookies(cookies(domain='.passport.bilibili.com'), 'https://www.bilibili.com/video/test'))

    def test_rejects_invalid_expired_oversized_and_unrelated_cookie_data(self):
        bad = [cookies(expiry='1'), cookies(domain='.example.com'), cookies(domain='.com'),
            'Cookie: SESSDATA=fixture', '{"cookies":[]}', cookies().replace('\t', ' '),
            cookies().replace('\tTRUE\t/', '\twrong\t/'), cookies(value='bad\x00value'),
            cookies(value='x' * 131072)]
        for text in bad:
            with self.subTest(kind=len(text)), self.assertRaises(RemoteMediaError):
                normalize_cookies(text, 'https://www.bilibili.com/video/test')

    def test_expired_entries_are_removed_and_empty_final_values_remain_parseable(self):
        data = cookies() + '.bilibili.com\tTRUE\t/\tFALSE\t1\told\texpired-value\n' + '.bilibili.com\tTRUE\t/\tFALSE\t0\tempty\t\n'
        result = normalize_cookies(data, 'https://www.bilibili.com/video/test')
        self.assertNotIn(b'expired-value', result)
        self.assertTrue(result.endswith(b'\tempty\t\n'))

    def test_error_messages_never_echo_provider_cookie_values(self):
        job = Mock(cookie_supplied=True)
        for error in (Exception('HTTP Error 403 with fixture-secret'), Exception('unsupported URL fixture-secret'), Exception('login required fixture-secret')):
            self.assertNotIn('fixture-secret', import_error_message(error, job))


class PrivateImportTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('cookie-owner')
        self.other = User.objects.create_user('cookie-other')
        self.profile = UserProfile.objects.create(user=self.user)
        self.other_profile = UserProfile.objects.create(user=self.other)
        self.factory = APIRequestFactory()
        self.test_root = Path(__file__).resolve().parents[2] / '.tmp-media-tests'
        self.test_root.mkdir(exist_ok=True)
        self.folder = tempfile.TemporaryDirectory(dir=self.test_root)
        self.override = override_settings(MEDIA_ROOT=str(Path(self.folder.name)/'media'),
            MEDIA_IMPORT_PRIVATE_DIR=str(Path(self.folder.name)/'private'), MEDIA_IMPORT_WORK_DIR=str(Path(self.folder.name)/'work'))
        self.override.enable()

    def tearDown(self):
        self.assertEqual(Path(self.folder.name).resolve().parent, self.test_root.resolve())
        self.override.disable(); self.folder.cleanup()

    def call(self, view=MediaImportListView, method='get', data=None, user=None, format='json', **kwargs):
        request = getattr(self.factory, method)('/api/music/imports/', data or {}, format=format)
        force_authenticate(request, user=user or self.user)
        return view.as_view()(request, **kwargs)

    def new_job(self, **kwargs):
        return MediaImportJob.objects.create(owner=self.profile, source_url='https://www.bilibili.com/video/test', **kwargs)

    def test_api_encrypts_cookie_and_saves_local_cover_without_exposing_private_inputs(self):
        response = self.call(method='post', format='multipart', data={'url':'https://www.bilibili.com/video/test',
            'cookie_text':cookies(), 'cover':SimpleUploadedFile('cover.png', png(), content_type='image/png')})
        self.assertEqual(response.status_code, 202, response.data)
        job = MediaImportJob.objects.get()
        self.assertTrue(job.cookie_supplied); self.assertTrue(job.cover_uploaded)
        folder = input_directory(job.id)
        self.assertNotIn(b'fixture-session', (folder/'cookies.enc').read_bytes())
        self.assertIn(b'fixture-session', read_cookies(job))
        self.assertEqual(Image.open(read_cover(job)).size, (12,12))
        for data in (response.data, self.call().data, self.call(MediaImportDetailView, job_id=job.id).data,
                     list(MediaImportJob.objects.values())):
            serialized = json.dumps(data, default=str)
            self.assertNotIn('fixture-session', serialized); self.assertNotIn('cookies.enc', serialized)
        before = (private_root()/'.cookie-key').read_bytes()
        cookie_cipher(); self.assertEqual((private_root()/'.cookie-key').read_bytes(), before)

    def test_cookie_file_upload_and_double_submission_validation(self):
        response = self.call(method='post', format='multipart', data={'url':'https://www.bilibili.com/video/test',
            'cookie_file':SimpleUploadedFile('cookies.txt', cookies().encode())})
        self.assertEqual(response.status_code, 202)
        response = self.call(method='post', format='multipart', data={'url':'https://www.bilibili.com/video/test',
            'cookie_file':SimpleUploadedFile('cookies.txt', cookies().encode()), 'cookie_text':cookies()})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(MediaImportJob.objects.count(), 1)

    def test_invalid_inputs_do_not_create_jobs_or_expose_cookie_text(self):
        for extra in ({'cookie_text':cookies(domain='.example.com')},
                      {'cover':SimpleUploadedFile('fake.png', b'<svg>not a raster</svg>')},
                      {'cover':SimpleUploadedFile('image.png', png()), 'cover_url':'https://example.com/cover.png'}):
            response = self.call(method='post', format='multipart', data={'url':'https://www.bilibili.com/video/test', **extra})
            self.assertEqual(response.status_code, 400)
            self.assertNotIn('fixture-session', json.dumps(response.data))
        self.assertFalse(MediaImportJob.objects.exists()); self.assertFalse(private_root().exists())

    def test_store_failure_rolls_back_job_and_removes_partially_written_inputs(self):
        key = uuid.uuid4()
        def partial(job, **kwargs):
            store_inputs(job, **kwargs)
            raise OSError('fixture disk failure')
        with patch('web.views.media_imports.store_inputs', side_effect=partial):
            response = self.call(method='post', data={'url':'https://www.bilibili.com/video/test', 'request_id':str(key), 'cookie_text':cookies()})
        self.assertEqual(response.status_code, 503)
        self.assertFalse(MediaImportJob.objects.exists()); self.assertFalse(input_directory(key).exists())

    def test_cancel_cleans_private_inputs_and_delete_record_keeps_song_and_audio(self):
        song = Song(uploader=self.profile, title='保留音乐')
        song.audio.save('keep.mp3', ContentFile(b'fixture audio'), save=False); song.save()
        job = self.new_job(cookie_supplied=True, song=song)
        store_inputs(job, cookies=normalize_cookies(cookies(), job.source_url))
        self.assertEqual(self.call(MediaImportDetailView, method='delete', user=self.other, job_id=job.id).status_code, 404)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.call(MediaImportDetailView, method='delete', job_id=job.id)
        self.assertEqual(response.data['job']['status'], 'cancelled'); self.assertFalse(input_directory(job.id).exists())
        with self.captureOnCommitCallbacks(execute=True):
            response = self.call(MediaImportDetailView, method='delete', job_id=job.id)
        self.assertIn('deleted_id', response.data); self.assertFalse(MediaImportJob.objects.filter(id=job.id).exists())
        self.assertTrue(Song.objects.filter(id=song.id).exists()); self.assertTrue(Path(song.audio.path).is_file())

    def test_bulk_clear_is_owned_and_preserves_running_jobs(self):
        self.new_job(status='failed'); self.new_job(status='succeeded')
        active = self.new_job()
        foreign = MediaImportJob.objects.create(owner=self.other_profile, source_url=active.source_url, status='failed')
        with self.captureOnCommitCallbacks(execute=True):
            response = self.call(method='delete')
        self.assertEqual(response.data['deleted_count'], 2)
        self.assertEqual(set(MediaImportJob.objects.values_list('id', flat=True)), {active.id, foreign.id})

    def test_cleanup_expires_old_jobs_and_does_not_delete_fresh_uncommitted_inputs(self):
        old = self.new_job(cookie_supplied=True, created_at=now()-timedelta(days=2))
        store_inputs(old, cookies=normalize_cookies(cookies(), old.source_url))
        orphan_id = uuid.uuid4(); fresh = input_directory(orphan_id); fresh.mkdir()
        cleanup_private_inputs()
        old.refresh_from_db(); self.assertEqual(old.status, 'failed')
        self.assertFalse(input_directory(old.id).exists()); self.assertTrue(fresh.is_dir())
        os.utime(fresh, (time.time()-7200, time.time()-7200)); cleanup_private_inputs()
        self.assertFalse(fresh.exists()); self.assertTrue((private_root()/'.cookie-key').is_file())

    def test_private_directory_cannot_be_a_public_media_directory(self):
        with override_settings(MEDIA_IMPORT_PRIVATE_DIR=str(Path(settings.MEDIA_ROOT)/'cookies')):
            with self.assertRaises(RemoteMediaError):
                private_root()
        from web.services.video_audio_import import work_directory
        with override_settings(MEDIA_IMPORT_WORK_DIR=str(Path(settings.MEDIA_ROOT)/'downloads')):
            with self.assertRaises(RemoteMediaError):
                work_directory()

    def test_real_cookiejar_receives_only_the_current_task_cookie(self):
        job = self.new_job(cookie_supplied=True)
        store_inputs(job, cookies=normalize_cookies(cookies(), job.source_url))
        path = Path(self.folder.name)/'task-cookies.txt'; path.write_bytes(read_cookies(job))
        with protected_youtube_dl({'quiet':True, 'cachedir':False, 'proxy':'', 'cookiefile':str(path)}, Mock()) as downloader:
            self.assertIn('fixture-session', downloader.cookiejar.get_cookie_header('https://api.bilibili.com/'))
            self.assertIsNone(downloader.cookiejar.get_cookie_header('https://example.com/'))

    def test_real_conversion_uses_user_cookie_and_uploaded_cover_and_cleans_inputs(self):
        if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
            self.skipTest('FFmpeg/ffprobe required')
        fixture = Path(self.folder.name)/'fixture.wav'
        with wave.open(str(fixture),'wb') as wav:
            wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(22050); wav.writeframes(b'\x00\x00'*22050)
        job = self.new_job(cookie_supplied=True, cover_uploaded=True)
        store_inputs(job, cookies=normalize_cookies(cookies(), job.source_url), cover=image_from_bytes(png()))
        seen = []
        def downloader(options, controller):
            seen.append(Path(options['cookiefile']))
            self.assertIn('fixture-session', seen[-1].read_text())
            class Download:
                def __enter__(self): return self
                def __exit__(self, *args): pass
                def extract_info(self, *args, **kwargs): return {'title':'本地封面歌曲','uploader':'作者','duration':1,'thumbnail':'https://example.com/unused.jpg'}
                def process_ie_result(self, *args, **kwargs): shutil.copyfile(fixture, options['outtmpl'].replace('%(ext)s','wav'))
            return Download()
        with override_settings(MEDIA_IMPORT_COOKIE_FILE='nonexistent-server-cookie'), patch('web.services.video_audio_import.public_target'), \
             patch('web.services.video_audio_import.protected_youtube_dl', side_effect=downloader), patch('web.services.video_audio_import.image_from_url') as remote:
            process_next_import(); remote.assert_not_called()
        job.refresh_from_db(); self.assertEqual(job.status, 'succeeded', job.message)
        self.assertTrue(job.song.cover); self.assertEqual(job.song.uploader_id, self.profile.id)
        self.assertFalse(input_directory(job.id).exists()); self.assertTrue(all(not path.exists() for path in seen))

    def test_worker_failure_cleans_cookie_and_never_returns_provider_exception_body(self):
        job = self.new_job(cookie_supplied=True)
        store_inputs(job, cookies=normalize_cookies(cookies(), job.source_url))
        with patch('web.services.video_audio_import.public_target'), patch('web.services.video_audio_import.executable', return_value='ffmpeg'), \
             patch('web.services.video_audio_import.protected_youtube_dl', side_effect=Exception('HTTP Error 403 fixture-session')):
            process_next_import()
        job.refresh_from_db(); self.assertEqual(job.status, 'failed')
        self.assertNotIn('fixture-session', job.message); self.assertFalse(input_directory(job.id).exists())
