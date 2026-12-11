import base64
import io
import os
import re
import subprocess
import tempfile
import wave
from pathlib import Path
from unittest.mock import Mock, patch

import requests
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from web.models.character import Character, Voice
from web.models.user import UserProfile
from web.services.voice_audio import VoiceAudioError, prepared_voice_audio
from web.services.voice_enrollment import DEFAULT_ENDPOINT, VoiceServiceError, create_voice
from web.views.create.character.voice.clone_voice.clone_voice import CloneVoiceView
from web.views.create.character.update import UpdateCharacterView


def wav(seconds=12, rate=16000):
    out=io.BytesIO()
    with wave.open(out,'wb') as stream:
        stream.setnchannels(1); stream.setsampwidth(2); stream.setframerate(rate)
        stream.writeframes(b'\x01\x00' * int(seconds*rate))
    return out.getvalue()


class EnrollmentTransportTests(SimpleTestCase):
    def setUp(self):
        self.environment=patch.dict(os.environ,{'ALI_KEY':'test-voice-key','VOICE_URL':DEFAULT_ENDPOINT},clear=True)
        self.environment.start(); self.addCleanup(self.environment.stop)
        self.post=patch('web.services.voice_enrollment.requests.post').start()
        self.addCleanup(patch.stopall)
        self.reply=Mock(status_code=200)
        self.reply.json.return_value={'output':{'voice_id':'cosyvoice-v3-flash-fixture'}}
        self.post.return_value=self.reply

    def test_chinese_display_name_becomes_valid_ascii_prefix_and_uses_audio(self):
        sample='data:audio/wav;base64,fixture'
        create_voice(sample,'我的温柔音色')
        body=self.post.call_args.kwargs['json']
        self.assertRegex(body['input']['prefix'],r'^[A-Za-z0-9]{1,10}$')
        self.assertEqual(body['input']['audio'],sample); self.assertNotIn('url',body['input'])
        self.assertEqual(body['input']['target_model'],'cosyvoice-v3-flash')
        self.assertFalse(self.post.call_args.kwargs['allow_redirects']); self.reply.close.assert_called_once()

    def test_default_endpoint_and_dashscope_key_fallback(self):
        with patch.dict(os.environ,{'DASHSCOPE_API_KEY':'test-fallback'},clear=True):
            create_voice('data:audio/wav;base64,fixture','voice123')
        self.assertEqual(self.post.call_args.args[0],DEFAULT_ENDPOINT)
        self.assertEqual(self.post.call_args.kwargs['headers']['Authorization'],'Bearer test-fallback')
        self.assertEqual(self.post.call_args.kwargs['json']['input']['prefix'],'voice123')

    def test_realtime_clone_uses_the_call_workspace_and_key(self):
        self.reply.json.return_value = {'output': {'voice': 'omni-test'}}
        with patch.dict(os.environ, {
            'FRIEND_REALTIME_API_BASE': 'https://workspace.example.com',
            'FRIEND_REALTIME_API_KEY': 'call-key',
        }):
            create_voice('fixture', 'myvoice', target_model='qwen3.8-omni-flash-realtime')
        self.assertEqual(self.post.call_args.args[0], 'https://workspace.example.com/api/v1/services/audio/tts/customization')
        self.assertEqual(self.post.call_args.kwargs['headers']['Authorization'], 'Bearer call-key')
        self.assertEqual(self.post.call_args.kwargs['json']['model'], 'qwen-voice-enrollment')

    def test_chat_endpoint_and_missing_key_fail_before_transmitting_audio(self):
        with patch.dict(os.environ,{'VOICE_URL':'https://api.example.com/v1/chat/completions'}):
            with self.assertRaisesRegex(VoiceServiceError,'不能使用聊天接口'): create_voice('fixture','中文')
        with patch.dict(os.environ,{},clear=True):
            with self.assertRaisesRegex(VoiceServiceError,'密钥'): create_voice('fixture','中文')
        self.post.assert_not_called()

    def test_provider_failures_preserve_safe_code_and_request_id(self):
        cases=[(401,'InvalidApiKey','invalid','鉴权'),(403,'AccessDenied','permission denied','未授权'),
               (400,'InvalidParameter','prefix invalid','音色编号'),(400,'QuotaExceeded','InsufficientBalance','余额'),
               (429,'Throttling','rate limited','频率'),(500,'InternalError','failed','暂时异常')]
        for status,code,message,hint in cases:
            self.reply.status_code=status
            self.reply.json.return_value={'code':code,'message':message,'request_id':'req-fixture'}
            with self.assertRaises(VoiceServiceError) as error: create_voice('fixture','name')
            self.assertIn(hint,str(error.exception)); self.assertEqual(error.exception.code,code)
            self.assertEqual(error.exception.request_id,'req-fixture')

    def test_error_never_exposes_key_audio_or_signed_url(self):
        self.reply.status_code=400
        self.reply.json.return_value={'code':'InvalidParameter','message':'test-voice-key Bearer sk-abc123 data:audio/wav;base64,QUJDREVGRw== https://example.com/a?token=private','request_id':'test-voice-key'}
        with self.assertRaises(VoiceServiceError) as error: create_voice('fixture','name')
        for secret in ('test-voice-key','sk-abc123','QUJDREVGRw==','token=private'):
            self.assertNotIn(secret,str(error.exception)); self.assertNotIn(secret,error.exception.request_id)

    def test_business_error_in_200_and_non_json_success_do_not_create_fake_success(self):
        self.reply.json.return_value={'code':'InvalidParameter','message':'audio decode failed'}
        with self.assertRaisesRegex(VoiceServiceError,'解码'): create_voice('fixture','name')
        self.reply.json.side_effect=ValueError('html')
        with self.assertRaises(VoiceServiceError) as error: create_voice('fixture','name')
        self.assertEqual(error.exception.code,'invalid_response')

    def test_timeout_is_not_retried_automatically(self):
        self.post.side_effect=requests.Timeout()
        with self.assertRaises(VoiceServiceError) as error: create_voice('fixture','name')
        self.assertEqual(error.exception.code,'timeout'); self.post.assert_called_once()


class VoiceAudioTests(SimpleTestCase):
    def test_valid_wav_can_be_sent_without_ffmpeg_and_round_trips(self):
        upload=SimpleUploadedFile('中文.wav',wav(),content_type='audio/wav')
        with patch('web.services.voice_audio._ffmpeg') as command:
            with prepared_voice_audio(upload) as (sample,duration):
                self.assertEqual(duration,12)
                data=base64.b64decode(sample.split(',')[1]); self.assertEqual(data,wav())
            command.assert_not_called()

    def test_duration_is_checked_from_audio_not_file_size(self):
        for seconds,code in [(2,'audio_too_short'),(301,'audio_too_long')]:
            with self.assertRaises(VoiceAudioError) as error:
                with prepared_voice_audio(SimpleUploadedFile('a.wav',wav(seconds))): pass
            self.assertEqual(error.exception.code,code)

    def test_five_minute_upload_uses_only_selected_thirty_seconds(self):
        data=bytearray(wav(300))
        offset=44+90*16000*2
        data[offset:offset+30*16000*2]=b'\x02\x00'*(30*16000)
        with prepared_voice_audio(SimpleUploadedFile('long.wav',bytes(data)),sample_start=90) as (sample,duration):
            self.assertEqual(duration,300)
            with wave.open(io.BytesIO(base64.b64decode(sample.split(',')[1])),'rb') as result:
                self.assertEqual(result.getnframes()/result.getframerate(),30)
                self.assertEqual(result.readframes(1),b'\x02\x00')

    def test_sample_offset_must_be_finite_and_leave_enough_audio(self):
        for start,code in [(-1,'invalid_sample_start'),('nan','invalid_sample_start'),('inf','invalid_sample_start'),(295,'sample_too_short')]:
            with self.assertRaises(VoiceAudioError) as error:
                with prepared_voice_audio(SimpleUploadedFile('long.wav',wav(300)),sample_start=start): pass
            self.assertEqual(error.exception.code,code)

    def test_missing_ffmpeg_reports_server_configuration_not_provider_rejection(self):
        with patch('web.services.voice_audio.shutil.which',return_value=None),patch.dict(os.environ,{'VOICE_FFMPEG_LOCATION':''}):
            with self.assertRaises(VoiceAudioError) as error:
                with prepared_voice_audio(SimpleUploadedFile('a.webm',b'fixture recording')): pass
        self.assertEqual(error.exception.code,'ffmpeg_missing'); self.assertEqual(error.exception.status,503)

    @patch('web.services.voice_audio._ffmpeg',return_value='ffmpeg-fixture')
    @patch('web.services.voice_audio.subprocess.run')
    def test_browser_webm_is_converted_and_private_files_are_removed_on_failure(self, run, command):
        temporary=[]
        def convert(args,**kwargs):
            target=Path(args[-1]); temporary.append(target.parent); target.write_bytes(wav())
            self.assertEqual(args[args.index('-protocol_whitelist')+1],'file,pipe')
            self.assertIn('pcm_s16le',args); self.assertIn('24000',args)
            return Mock(returncode=0)
        run.side_effect=convert
        with self.assertRaisesRegex(RuntimeError,'provider failed'):
            with prepared_voice_audio(SimpleUploadedFile('a.webm',b'fixture recording')) as (sample,_):
                self.assertTrue(sample.startswith('data:audio/wav;base64,'))
                raise RuntimeError('provider failed')
        self.assertTrue(temporary); self.assertFalse(temporary[0].exists())

    @patch('web.services.voice_audio._ffmpeg',return_value='ffmpeg-fixture')
    @patch('web.services.voice_audio.subprocess.run')
    def test_decode_errors_and_timeouts_are_actionable(self, run, command):
        run.return_value=Mock(returncode=1)
        with self.assertRaises(VoiceAudioError) as error:
            with prepared_voice_audio(SimpleUploadedFile('a.mp3',b'broken')): pass
        self.assertEqual(error.exception.code,'audio_decode_failed')
        run.side_effect=subprocess.TimeoutExpired('ffmpeg',35)
        with self.assertRaises(VoiceAudioError) as error:
            with prepared_voice_audio(SimpleUploadedFile('a.mp3',b'broken')): pass
        self.assertEqual(error.exception.code,'audio_timeout')


class CloneVoiceViewTests(TestCase):
    def setUp(self):
        self.user=User.objects.create_user('voice-user')
        self.factory=APIRequestFactory()

    def call(self,name='我的音色',seconds=12,start=0,user=None,rate=16000,**fields):
        request=self.factory.post('/api/clone/',{'name':name,'sample_start':start,'audio':SimpleUploadedFile('录音.wav',wav(seconds, rate),content_type='audio/wav'),**fields},format='multipart')
        force_authenticate(request,user or self.user)
        return CloneVoiceView.as_view()(request)

    @patch('web.views.create.character.voice.clone_voice.clone_voice.create_voice')
    def test_chinese_display_name_is_preserved_and_no_public_media_is_needed(self, create):
        create.side_effect = [{'output': {'voice_id': 'cosyvoice-v3-flash-fixture'}}, {'output': {'voice': 'omni-test'}}]
        response=self.call('温柔的中文音色', rate=24000)
        self.assertEqual(response.status_code,200); self.assertEqual(Voice.objects.get().name,'温柔的中文音色')
        self.assertTrue(create.call_args.args[0].startswith('data:audio/wav;base64,'))
        self.assertEqual(response.data['audio_duration'],12)
        self.assertTrue(response.data['voice']['has_realtime_voice'])
        self.assertEqual(create.call_args_list[0].args[0], create.call_args_list[1].args[0])

    @patch('web.views.create.character.voice.clone_voice.clone_voice.create_voice')
    def test_long_recording_reports_original_and_sample_durations(self, create):
        create.return_value={'output':{'voice_id':'cosyvoice-v3-flash-fixture'}}
        response=self.call(seconds=300,start=90,realtime_clone='false')
        self.assertEqual(response.status_code,200)
        self.assertEqual((response.data['audio_duration'],response.data['sample_start'],response.data['sample_duration']),(300,90,30))

    @patch('web.views.create.character.voice.clone_voice.clone_voice.create_voice')
    def test_rejection_returns_diagnostics_without_creating_voice(self, create):
        create.side_effect=VoiceServiceError('检查模型权限',code='AccessDenied',request_id='req-fixture',upstream_status=403)
        response=self.call()
        self.assertEqual(response.status_code,502); self.assertEqual(response.data['code'],'AccessDenied')
        self.assertEqual(response.data['request_id'],'req-fixture'); self.assertFalse(Voice.objects.exists())

    def test_short_audio_is_rejected_before_provider(self):
        request=self.factory.post('/api/clone/',{'audio':SimpleUploadedFile('a.wav',wav(2))},format='multipart')
        force_authenticate(request,self.user)
        with patch('web.views.create.character.voice.clone_voice.clone_voice.create_voice') as create:
            response=CloneVoiceView.as_view()(request)
        self.assertEqual(response.status_code,400); self.assertEqual(response.data['code'],'audio_too_short'); create.assert_not_called()

    @patch('web.views.create.character.voice.clone_voice.clone_voice.create_voice', return_value={'output': {'voice': 'omni-test'}})
    def test_sync_reuses_ordinary_voice_and_updates_only_owned_character(self, create):
        profile = UserProfile.objects.create(user=self.user)
        stranger = User.objects.create_user('other-voice-user')
        stranger_profile = UserProfile.objects.create(user=stranger)
        voice = Voice.objects.create(name='旧音色', voice_id='ordinary')
        character = Character.objects.create(author=profile, name='我的角色', voice=voice)
        other_character = Character.objects.create(author=stranger_profile, name='另一个角色', voice=voice)
        fields = {'sync_character_id': character.id, 'sync_voice_id': voice.id}
        self.assertEqual(self.call(user=stranger, **fields).status_code, 404)
        response = self.call(**fields)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['character_synced'])
        create.assert_called_once()
        character.refresh_from_db()
        other_character.refresh_from_db()
        self.assertEqual(character.voice.voice_id, voice.voice_id)
        self.assertEqual(character.voice.realtime_voice_id, 'omni-test')
        self.assertEqual(other_character.voice_id, voice.id)

    @patch('web.views.create.character.voice.clone_voice.clone_voice.create_voice', return_value={'output': {'voice': 'omni-test'}})
    def test_sync_targets_the_dropdown_selection_and_checks_the_saved_voice(self, create):
        profile = UserProfile.objects.create(user=self.user)
        previous_voice = Voice.objects.create(name='当前音色', voice_id='old')
        target = Voice.objects.create(name='新选中的音色', voice_id='picked')
        character = Character.objects.create(author=profile, name='我的角色', voice=previous_voice)
        fields = {'sync_character_id': character.id, 'sync_voice_id': target.id}
        self.assertEqual(self.call(**fields, sync_expected_voice_id='').status_code, 409)
        create.assert_not_called()
        response = self.call(**fields, sync_expected_voice_id=previous_voice.id)
        self.assertEqual(response.status_code, 200)
        character.refresh_from_db()
        self.assertEqual(character.voice.voice_id, target.voice_id)
        self.assertEqual(character.voice.name, target.name)
        self.assertEqual(character.voice.realtime_voice_id, 'omni-test')
        omni_sample = base64.b64decode(create.call_args.args[0].split(',')[1])
        with wave.open(io.BytesIO(omni_sample), 'rb') as decoded:
            self.assertEqual(decoded.getframerate(), 24000)
            self.assertEqual(decoded.getnchannels(), 1)

    def test_apply_voice_to_a_role_without_images_and_reject_stale_edits(self):
        profile = UserProfile.objects.create(user=self.user)
        character = Character.objects.create(author=profile, name='没有图片的角色')
        picked = Voice.objects.create(name='已选音色', voice_id='picked')
        data = {'character_id': character.id, 'voice_id': picked.id, 'expected_voice_id': None}
        request = self.factory.patch('/api/create/character/update/', data, format='json')
        force_authenticate(request, self.user)
        response = UpdateCharacterView.as_view()(request)
        self.assertEqual(response.status_code, 200)
        character.refresh_from_db()
        self.assertEqual(character.voice_id, picked.id)
        self.assertEqual(character.name, '没有图片的角色')
        data['voice_id'] = Voice.objects.create(name='过期页面的音色', voice_id='stale').id
        request = self.factory.patch('/api/create/character/update/', data, format='json')
        force_authenticate(request, self.user)
        self.assertEqual(UpdateCharacterView.as_view()(request).status_code, 409)
        character.refresh_from_db()
        self.assertEqual(character.voice_id, picked.id)
