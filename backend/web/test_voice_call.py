import json
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from web.models.character import Character, Voice
from web.models.friend import Friend, Message, SystemPrompt, VoiceCall
from web.models.user import UserProfile
from web.views.friend.voice_call import (
    FriendVoiceCallCollectionView,
    FriendVoiceCallDetailView,
    FriendVoiceCallEndView,
    FriendVoiceCallTurnsView,
    FriendVoiceSDPView,
)
from web.views.friend.message.memory.update import create_human_message


class FriendVoiceCallTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('voice-owner')
        self.stranger = User.objects.create_user('voice-stranger')
        self.profile = UserProfile.objects.create(user=self.user, profile='正在准备考试，喜欢爵士乐')
        self.stranger_profile = UserProfile.objects.create(user=self.stranger)
        self.character = Character.objects.create(author=self.profile, name='小澄', profile='温柔、善于倾听')
        self.friend = Friend.objects.create(me=self.profile, character=self.character, memory='用户最近在准备六级考试。')
        self.stranger_friend = Friend.objects.create(me=self.stranger_profile, character=self.character)
        SystemPrompt.objects.create(title='回复', order_number=0, prompt='请用自然友好的方式交流。')
        self.factory = APIRequestFactory()

    def call_view(self, view, data=None, method='post', user=None, call_id=None):
        request = getattr(self.factory, method)('/api/friend/voice-calls/', data or {}, format='json')
        force_authenticate(request, user=user or self.user)
        if call_id is None:
            return view.as_view()(request)
        return view.as_view()(request, call_id=call_id)

    @patch('web.views.friend.voice_call.provider_config', return_value=('https://workspace.example', 'server-secret', 'qwen3.8-omni-flash-realtime'))
    def test_consent_is_required_and_call_uses_existing_friend_context(self, provider):
        rejected = self.call_view(FriendVoiceCallCollectionView, {'friend_id': self.friend.id})
        self.assertEqual(rejected.status_code, 400)
        provider.assert_not_called()

        self.character.voice = Voice.objects.create(
            name='小澄的音色', voice_id='ordinary-voice',
            realtime_voice_id='custom-realtime-voice', realtime_voice_model='qwen3.8-omni-flash-realtime',
        )
        self.character.save(update_fields=['voice'])
        Message.objects.create(friend=self.friend, user_message='我最近特别忙', output='记得照顾自己', input='{}')
        created = self.call_view(FriendVoiceCallCollectionView, {'friend_id': self.friend.id, 'consent': True})
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.data['friend']['id'], self.friend.id)
        self.assertEqual(created.data['voice'], 'custom-realtime-voice')
        self.assertEqual(created.data['voice_source'], 'character')
        self.assertIn('六级考试', created.data['instructions'])
        self.assertIn('温柔、善于倾听', created.data['instructions'])
        self.assertIn('爵士乐', created.data['instructions'])
        self.assertIn('我最近特别忙', created.data['instructions'])
        self.assertNotIn('server-secret', str(created.data))
        self.assertEqual(VoiceCall.objects.count(), 1)

    @patch('web.views.friend.voice_call.provider_config', return_value=('https://workspace.example', 'server-secret', 'qwen3.8-omni-flash-realtime'))
    def test_incompatible_voice_blocks_the_call_instead_of_using_the_provider_default(self, provider):
        self.character.voice = Voice.objects.create(
            name='旧音色', voice_id='ordinary-voice',
            realtime_voice_id='old-realtime-voice', realtime_voice_model='qwen3.5-omni-flash-realtime',
        )
        self.character.save(update_fields=['voice'])
        data = {'friend_id': self.friend.id}
        profile = self.call_view(FriendVoiceCallCollectionView, data, method='get')
        self.assertFalse(profile.data['friend']['realtime_voice_ready'])
        self.assertEqual(profile.data['friend']['editable_character_id'], self.character.id)
        created = self.call_view(FriendVoiceCallCollectionView, {**data, 'consent': True})
        self.assertEqual(created.status_code, 409)
        self.assertFalse(VoiceCall.objects.exists())

    def test_voice_turns_are_idempotent_and_saved_in_shared_message_history(self):
        call = VoiceCall.objects.create(friend=self.friend, model_name='qwen3.8-omni-flash-realtime')
        body = {'turns': [{'sequence': 1, 'user_text': '考试复习到很晚', 'assistant_text': '今晚先休息一下。'}]}
        first = self.call_view(FriendVoiceCallTurnsView, body, call_id=call.id)
        second = self.call_view(FriendVoiceCallTurnsView, body, call_id=call.id)
        self.assertEqual(first.data['saved'], 1)
        self.assertEqual(second.data['saved'], 0)
        row = Message.objects.get()
        self.assertEqual(row.source, 'voice')
        self.assertEqual(row.voice_call_id, call.id)
        self.assertEqual(row.user_message, '考试复习到很晚')
        self.assertEqual(json.loads(row.input)['source'], 'voice')

    def test_existing_memory_pipeline_receives_voice_source_marker(self):
        Message.objects.create(friend=self.friend, source='voice', user_message='我用语音说了这件事', input='{}', output='记下了')
        content = create_human_message(self.friend).content
        self.assertIn('【来源：实时语音】', content)
        self.assertIn('我用语音说了这件事', content)

    def test_foreign_user_cannot_read_or_write_another_users_call(self):
        call = VoiceCall.objects.create(friend=self.friend)
        detail = self.call_view(FriendVoiceCallDetailView, method='get', user=self.stranger, call_id=call.id)
        turns = self.call_view(FriendVoiceCallTurnsView, {'turns': []}, user=self.stranger, call_id=call.id)
        self.assertEqual(detail.status_code, 404)
        self.assertEqual(turns.status_code, 404)

    @patch('web.services.ai_sse.collect_stream', return_value='用户正在准备考试。')
    @patch('web.views.friend.message.memory.update.update_memory')
    def test_end_summarizes_shared_history_and_clamps_metrics(self, update_memory, summarize):
        call = VoiceCall.objects.create(friend=self.friend)
        Message.objects.create(friend=self.friend, voice_call=call, voice_turn_index=1,
                               source='voice', user_message='考试复习到很晚', output='可以安排休息。', input='{}')
        response = self.call_view(FriendVoiceCallEndView,
            {'performance': {'connect_ms': 900, 'asr_final_ms': 340, 'interrupt_ms': -10, 'secret': 'drop'}},
            call_id=call.id)
        call.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(call.status, 'ended')
        self.assertEqual(call.performance, {'connect_ms': 900, 'asr_final_ms': 340, 'interrupt_ms': 0})
        self.assertEqual(call.transcript_summary, '用户正在准备考试。')
        update_memory.assert_called_once()
        summarize.assert_called_once()

    def test_deleting_call_removes_only_its_voice_messages(self):
        call = VoiceCall.objects.create(friend=self.friend)
        voice_message = Message.objects.create(friend=self.friend, voice_call=call, source='voice', user_message='语音内容', input='{}', output='回复')
        text_message = Message.objects.create(friend=self.friend, user_message='文字内容', input='{}', output='文字回复')
        response = self.call_view(FriendVoiceCallDetailView, method='delete', call_id=call.id)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Message.objects.filter(pk=voice_message.pk).exists())
        self.assertTrue(Message.objects.filter(pk=text_message.pk).exists())

    @patch('web.views.friend.voice_call.requests.post')
    @patch('web.views.friend.voice_call.provider_config', return_value=('https://workspace.example', 'server-secret', 'qwen3.8-omni-flash-realtime'))
    def test_sdp_exchange_keeps_api_key_server_side(self, provider_config, post):
        call = VoiceCall.objects.create(friend=self.friend)
        upstream = Mock(status_code=200, text='v=0\r\no=- 1 1 IN IP4 127.0.0.1\r\n')
        post.return_value = upstream
        request = self.factory.generic('POST', '/api/friend/voice-calls/', b'v=0\r\no=browser\r\n',
                                       content_type='application/sdp', HTTP_ACCEPT='*/*')
        force_authenticate(request, user=self.user)
        response = FriendVoiceSDPView.as_view()(request, call_id=call.id)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/sdp')
        self.assertNotIn('server-secret', response.content.decode())
        self.assertEqual(post.call_args.kwargs['headers']['Authorization'], 'Bearer server-secret')
        upstream.close.assert_called_once()
