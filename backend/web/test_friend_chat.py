import json
from queue import Queue
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.test import TestCase
from langchain_core.messages import AIMessageChunk, HumanMessage
from rest_framework.test import APIRequestFactory, force_authenticate

from web.models.character import Character
from web.models.friend import Friend, Message
from web.models.user import UserProfile
from web.views.friend.get_list import GetListFriendView
from web.views.friend.message.chat.chat import MessageChatView
from web.views.friend.message.get_history import GetHistoryView


class FriendChatTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('friend-owner')
        self.other = User.objects.create_user('stranger')
        profile = UserProfile.objects.create(user=self.user)
        self.character = Character.objects.create(author=profile, name='好友', profile='介绍')
        self.friend = Friend.objects.create(me=profile, character=self.character)
        self.factory = APIRequestFactory()

    def request(self, view, data, method='get', user=None):
        request = getattr(self.factory, method)('/api/friend/', data, format='json' if method == 'post' else None)
        force_authenticate(request, user=user or self.user)
        return view.as_view()(request)

    def test_history_is_owned_ordered_and_contains_time(self):
        for index in range(23):
            Message.objects.create(friend=self.friend, user_message=f'问题 {index}', output='回复')
        response = self.request(GetHistoryView, {'friend_id': self.friend.id})
        self.assertEqual(len(response.data['messages']), 20)
        self.assertTrue(response.data['has_more'])
        self.assertIn('created_at', response.data['messages'][0])
        oldest = response.data['messages'][-1]['id']
        page = self.request(GetHistoryView, {'friend_id': self.friend.id, 'last_message_id': oldest})
        self.assertEqual(len(page.data['messages']), 3)
        self.assertFalse(page.data['has_more'])
        self.assertEqual(self.request(GetHistoryView, {'friend_id': self.friend.id}, user=self.other).data['messages'], [])

    def test_friend_list_handles_missing_images(self):
        response = self.request(GetListFriendView, {})
        self.assertEqual(response.data['result'], 'success')
        self.assertEqual(response.data['friends'][0]['character']['photo'], '')

    def test_conversation_list_returns_only_own_latest_preview_in_one_query(self):
        Message.objects.create(friend=self.friend,user_message='旧问题',output='旧回复')
        Message.objects.create(friend=self.friend,user_message='新问题',output='最新回答'*100)
        other_profile=UserProfile.objects.create(user=self.other)
        other_friend=Friend.objects.create(me=other_profile,character=self.character)
        Message.objects.create(friend=other_friend,user_message='私密问题',output='其他用户的记录')
        with self.assertNumQueries(1):
            response=self.request(GetListFriendView,{})
        self.assertEqual(len(response.data['friends']),1)
        item=response.data['friends'][0]
        self.assertEqual(item['last_message'],('最新回答'*100)[:120]);self.assertIn('updated_at',item)

    def test_text_only_stream_needs_no_voice_and_saves_before_done_without_truncating_reply(self):
        app = Mock()
        app.stream.return_value = [(AIMessageChunk(content='长' * 1500), {})]
        view = MessageChatView()
        with patch.object(view, 'work') as voice, patch('web.views.friend.message.chat.chat.update_memory') as memory:
            wire = view.event_stream(app, {'messages': [HumanMessage('问题')]}, self.friend, '问题', False)
            for frame in wire:
                if '[DONE]' in frame:
                    self.assertEqual(Message.objects.get().output, '长' * 1500)
            voice.assert_not_called(); memory.assert_not_called()

    def test_disconnect_saves_received_text_and_closes_generator(self):
        app = Mock(); app.stream.return_value = [(AIMessageChunk(content='保留这段'), {})]
        wire = MessageChatView().event_stream(app, {'messages': [HumanMessage('问题')]}, self.friend, '问题', False)
        next(wire)
        self.assertIn('保留这段', next(wire))
        wire.close()
        self.assertEqual(Message.objects.get().output, '保留这段')

    def test_invalid_input_is_rejected_before_calling_model(self):
        with patch('web.views.friend.message.chat.chat.build_chat_graph') as create:
            for text in ('', 'x' * 1001):
                response = self.request(MessageChatView, {'friend_id': self.friend.id, 'message': text}, 'post')
                self.assertEqual(response.status_code, 400)
            create.assert_not_called()

    def test_voice_sender_finishes_task_after_sending_text(self):
        app = Mock(); app.stream.return_value = [(AIMessageChunk(content='你好'), {})]
        sent = []

        class Socket:
            async def send(self, value):
                sent.append(json.loads(value))

        routine = MessageChatView().tts_sender(app, {}, Queue(), Socket(), 'test-task')
        with self.assertRaises(StopIteration):
            routine.send(None)  # fake send is immediate and needs no network event loop
        self.assertEqual([item['header']['action'] for item in sent], ['continue-task', 'finish-task'])
        self.assertTrue(all(item['header']['task_id'] == 'test-task' for item in sent))
