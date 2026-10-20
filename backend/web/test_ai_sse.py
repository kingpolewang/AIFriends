import json
import os
from unittest.mock import patch

import requests
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from web.models.collaboration import MultiAgentMessage, MultiAgentParticipant, MultiAgentRoom
from web.models.user import UserProfile
from web.services.ai_sse import AIServiceError, completion_url, stream_chat_completion
from web.views.multi_agent import MultiAgentConnectionTestView, MultiAgentMessageView, MultiAgentRoomDetailView, MultiAgentRoomListView


class FakeResponse:
    def __init__(self, lines=None, status=200, payload=None):
        self.status_code = status
        self.lines = lines or []
        self.payload = payload or {}
        self.closed = False

    def iter_content(self, chunk_size):
        yield json.dumps(self.payload).encode('utf-8')

    def iter_lines(self, chunk_size, decode_unicode):
        assert chunk_size == 1 and decode_unicode is False
        yield from self.lines

    def close(self):
        self.closed = True


def frames(*contents):
    result = [b': heartbeat', b'']
    for text in contents:
        result += [('data: ' + json.dumps({'choices': [{'delta': {'content': text}}]}, ensure_ascii=False)).encode('utf-8'), b'']
    return result + [b'data: [DONE]', b'']


class SSETransportTests(SimpleTestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {'API_BASE': 'https://system.example/v1', 'API_KEY': 'system-test-key'}, clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def call(self, response, **kwargs):
        with patch('web.services.ai_sse.requests.post', return_value=response) as post:
            iterator, returned = stream_chat_completion([{'role': 'user', 'content': '你好'}], 'u2-flash', **kwargs)
            output = ''.join(iterator)
            self.assertIs(returned, response)
            return output, post.call_args

    def test_unisound_full_endpoint_is_not_appended_twice(self):
        url = 'https://maas-api.unisound.com/v1/chat/completions'
        self.assertEqual(completion_url(url), url)
        self.assertEqual(completion_url(url + '/'), url)
        self.assertEqual(completion_url('https://maas-api.unisound.com/v1'), url)
        self.assertEqual(completion_url(url + '?api-version=1'), url + '?api-version=1')

    def test_custom_pair_is_used_even_when_old_system_checkbox_was_true(self):
        response = FakeResponse(frames('你好', '，世界'))
        output, call = self.call(response, api_base='https://maas-api.unisound.com/v1', api_key='Bearer custom-test-key', use_system_api=True)
        self.assertEqual(output, '你好，世界')
        self.assertEqual(call.args[0], 'https://maas-api.unisound.com/v1/chat/completions')
        self.assertEqual(call.kwargs['headers']['Authorization'], 'Bearer custom-test-key')
        self.assertEqual(set(call.kwargs['json']), {'model', 'messages', 'stream'})
        self.assertTrue(call.kwargs['json']['stream'])
        self.assertTrue(response.closed)

    def test_partial_custom_config_never_sends_system_secret(self):
        for config in ({'api_base': 'https://custom.example/v1'}, {'api_key': 'custom-test-key'}, {'use_system_api': False}):
            with patch('web.services.ai_sse.requests.post') as post:
                with self.assertRaises(AIServiceError):
                    stream_chat_completion([], **config)
                post.assert_not_called()

    def test_system_config_used_only_with_no_custom_values(self):
        _, call = self.call(FakeResponse(frames('OK')))
        self.assertEqual(call.kwargs['headers']['Authorization'], 'Bearer system-test-key')
        self.assertEqual(call.args[0], 'https://system.example/v1/chat/completions')

    def test_invalid_url_and_key_whitespace_are_rejected(self):
        for config in ({'api_base': 'not-a-url', 'api_key': 'key'}, {'api_base': 'https://custom.example', 'api_key': 'bad\nkey'}):
            with self.assertRaises(AIServiceError):
                stream_chat_completion([], **config)

    def test_authentication_failure_redacts_key_and_closes_response(self):
        response = FakeResponse(status=401, payload={'error': {'message': 'Invalid key: system-test-key'}})
        with patch('web.services.ai_sse.requests.post', return_value=response):
            with self.assertRaises(AIServiceError) as caught:
                stream_chat_completion([])
        self.assertEqual(caught.exception.status, 401)
        self.assertIn('HTTP 401', str(caught.exception))
        self.assertNotIn('system-test-key', str(caught.exception))
        self.assertTrue(response.closed)

    def test_unknown_model_and_quota_errors_are_distinguishable(self):
        for status in (400, 403, 404, 429, 503):
            response = FakeResponse(status=status, payload={'error': {'message': 'model unavailable'}})
            with patch('web.services.ai_sse.requests.post', return_value=response):
                with self.assertRaises(AIServiceError) as caught:
                    stream_chat_completion([])
            self.assertEqual(caught.exception.status, status)
            self.assertIn(f'HTTP {status}', str(caught.exception))

    def test_stream_error_payload_does_not_disappear(self):
        response = FakeResponse([b'event: error', b'data: {"error": {"message": "quota exceeded"}}', b''])
        with patch('web.services.ai_sse.requests.post', return_value=response):
            iterator, _ = stream_chat_completion([])
            with self.assertRaises(AIServiceError) as caught:
                list(iterator)
        self.assertIn('quota exceeded', str(caught.exception))
        self.assertTrue(response.closed)

    def test_stream_keeps_partial_text_before_reporting_interruption(self):
        response = FakeResponse(frames('已输出')[0:-2] + [b'data: {"error": {"message": "interrupted"}}', b''])
        with patch('web.services.ai_sse.requests.post', return_value=response):
            iterator, _ = stream_chat_completion([])
            self.assertEqual(next(iterator), '已输出')
            with self.assertRaises(AIServiceError):
                next(iterator)

    def test_empty_or_non_streaming_reply_is_not_fake_success(self):
        for lines in ([b'data: [DONE]', b''], [b'{"choices": [{"message": {"content": "not streamed"}}]}'], [b'data: bad-json', b'']):
            with patch('web.services.ai_sse.requests.post', return_value=FakeResponse(lines)):
                iterator, _ = stream_chat_completion([])
                with self.assertRaises(AIServiceError):
                    list(iterator)

    def test_multiline_sse_and_frames_without_blank_separator(self):
        for lines in (
            [b'data: {"choices":', b'data: [{"delta": {"content": "OK"}}]}', b''],
            [b'data: {"choices": [{"delta": {"content": "A"}}]}', b'data: {"choices": [{"delta": {"content": "B"}}]}'],
        ):
            output, _ = self.call(FakeResponse(lines))
            self.assertIn(output, ('OK', 'AB'))

    def test_timeout_and_connection_error_have_safe_messages(self):
        for failure in (requests.Timeout('secret-url'), requests.ConnectionError('secret-url')):
            with patch('web.services.ai_sse.requests.post', side_effect=failure):
                with self.assertRaises(AIServiceError) as caught:
                    stream_chat_completion([])
            self.assertNotIn('secret-url', str(caught.exception))


class MultiAgentCustomAPITests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.user = User.objects.create_user('custom-api-user')
        self.profile = UserProfile.objects.create(user=self.user, can_configure_multi_agent=True)
        self.room = MultiAgentRoom.objects.create(owner=self.profile, name='山海对话', model_name='u2-flash', agent_count=1, system_prompt='房间系统提示词')
        self.agent = MultiAgentParticipant.objects.create(room=self.room, display_name='山海助手', model_name='u2-flash',
            api_base='https://maas-api.unisound.com/v1/chat/completions', api_key='custom-test-key', use_system_api=False, system_prompt='独立角色提示词')

    def request(self, view, data, method='post', room=True):
        request = getattr(self.factory, method)('/api/multi-agent/', data, format='json')
        force_authenticate(request, user=self.user)
        return view.as_view()(request, **({'room_id': self.room.id} if room else {}))

    def events(self, response):
        return [json.loads(line[6:]) for chunk in response.streaming_content for line in chunk.decode().splitlines() if line.startswith('data: ')]

    def test_model_and_saved_key_survive_partial_edit_without_changing_agent_id(self):
        response = self.request(MultiAgentRoomDetailView, {'participants': [{'id': self.agent.id, 'name': '新名称', 'api_key': '', 'api_base': self.agent.api_base}]}, method='patch')
        self.assertEqual(response.status_code, 200)
        self.agent.refresh_from_db(); self.room.refresh_from_db()
        self.assertEqual(self.agent.api_key, 'custom-test-key')
        self.assertEqual(self.agent.system_prompt, '独立角色提示词')
        self.assertEqual(self.room.model_name, 'u2-flash')
        self.assertEqual(self.room.participants.count(), 1)

    def test_incomplete_config_rolls_back_entire_room_edit(self):
        response = self.request(MultiAgentRoomDetailView, {'name': '不应保存', 'participants': [{'id': self.agent.id, 'api_base': '', 'api_key': 'new-key'}]}, method='patch')
        self.assertEqual(response.status_code, 400)
        self.room.refresh_from_db(); self.agent.refresh_from_db()
        self.assertEqual(self.room.name, '山海对话')
        self.assertEqual(self.agent.api_key, 'custom-test-key')

    def test_explicit_switch_to_system_clears_hidden_custom_key(self):
        response = self.request(MultiAgentRoomDetailView, {'participants': [{'id': self.agent.id, 'api_base': '', 'api_key': '', 'use_system_api': True, 'clear_api_key': True}]}, method='patch')
        self.assertEqual(response.status_code, 200)
        self.agent.refresh_from_db()
        self.assertEqual(self.agent.api_key, '')
        self.assertTrue(self.agent.use_system_api)

    def test_custom_model_is_not_replaced_by_deepseek(self):
        response = self.request(MultiAgentRoomListView, {'name': '自定义模型', 'model_name': 'my-provider-model-2026'}, room=False)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['room']['model_name'], 'my-provider-model-2026')

    def test_stream_passes_user_role_and_both_system_prompts(self):
        with patch('web.views.multi_agent.stream_chat_completion', return_value=(iter(['你', '好']), FakeResponse())) as call:
            events = self.events(self.request(MultiAgentMessageView, {'message': '用户问题'}))
        arguments = call.call_args
        conversation = arguments.args[0]
        self.assertEqual(conversation[0]['role'], 'system')
        self.assertIn('房间系统提示词', conversation[0]['content'])
        self.assertIn('独立角色提示词', conversation[0]['content'])
        self.assertEqual(conversation[-1]['role'], 'user')
        self.assertEqual(arguments.args[1], 'u2-flash')
        self.assertEqual(arguments.kwargs['api_key'], 'custom-test-key')
        self.assertEqual([e['content'] for e in events if e['type'] == 'delta'], ['你', '好'])

    def test_failure_is_error_event_and_system_record_not_fabricated_reply(self):
        with patch('web.views.multi_agent.stream_chat_completion', side_effect=AIServiceError('模型不存在（HTTP 404）', status=404)):
            with self.assertLogs('web.views.multi_agent', level='WARNING') as logs:
                events = self.events(self.request(MultiAgentMessageView, {'message': '你好'}))
        errors = [e for e in events if e['type'] == 'agent_error']
        self.assertEqual(errors[0]['upstream_status'], 404)
        self.assertNotIn('custom-test-key', '\n'.join(logs.output))
        self.assertEqual(self.room.messages.filter(speaker_type='agent').count(), 0)
        self.assertIn('HTTP 404', self.room.messages.get(speaker_type='system').content)

    def test_connection_test_uses_saved_key_without_exposing_or_saving_it(self):
        with patch('web.views.multi_agent.stream_chat_completion', return_value=(iter(['OK']), FakeResponse())) as call:
            response = self.request(MultiAgentConnectionTestView, {'id': self.agent.id, 'api_key': '', 'model_name': 'u2-flash'}, room=False)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(call.call_args.kwargs['api_key'], 'custom-test-key')
        self.assertNotIn('custom-test-key', json.dumps(response.data))
        self.assertEqual(MultiAgentMessage.objects.count(), 0)

    def test_testing_someone_elses_saved_key_is_denied(self):
        other = User.objects.create_user('other')
        other_profile = UserProfile.objects.create(user=other)
        other_room = MultiAgentRoom.objects.create(owner=other_profile, name='别人的房间')
        other_agent = MultiAgentParticipant.objects.create(room=other_room, display_name='Other')
        with patch('web.views.multi_agent.stream_chat_completion') as call:
            response = self.request(MultiAgentConnectionTestView, {'id': other_agent.id}, room=False)
        self.assertEqual(response.status_code, 404)
        call.assert_not_called()

    def test_disabled_agents_keep_their_custom_credentials(self):
        self.agent.enabled = False
        self.agent.save()
        response = self.request(MultiAgentMessageView, {'message': '不要重置配置'})
        self.assertEqual(response.status_code, 400)
        self.agent.refresh_from_db()
        self.assertEqual(self.agent.api_key, 'custom-test-key')
        self.assertEqual(self.room.messages.count(), 0)
