import json
import threading
import time
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, SimpleTestCase
from django.utils.timezone import now
from rest_framework.test import APIRequestFactory, force_authenticate

from web.models.collaboration import MultiAgentMessage, MultiAgentParticipant, MultiAgentRoom, MultiAgentRun
from web.models.user import UserProfile
from web.services.multi_agent_runs import DiscussionStopped, RunController, UpstreamPump
from web.views.multi_agent import MultiAgentMessageView, MultiAgentRoomDetailView, MultiAgentRunControlView


class FakeResponse:
    def __init__(self):
        self.closed = threading.Event()

    def close(self):
        self.closed.set()


def event(chunk):
    for line in chunk.decode().splitlines():
        if line.startswith('data: '):
            return json.loads(line[6:])
    return None


class MultiAgentRunTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.owner = User.objects.create_user('run-owner')
        self.profile = UserProfile.objects.create(user=self.owner, can_configure_multi_agent=True)
        self.room = MultiAgentRoom.objects.create(owner=self.profile, name='讨论控制', agent_count=2)
        for i in range(2):
            MultiAgentParticipant.objects.create(room=self.room, display_name=f'Agent {i}', order_number=i)

    def request(self, view, data=None, user=None, method='post'):
        request = getattr(self.factory, method)('/api/multi-agent/', data or {}, format='json')
        force_authenticate(request, user=user or self.owner)
        return view.as_view()(request, room_id=self.room.id)

    def control(self, run, action, user=None):
        return self.request(MultiAgentRunControlView, {'run_id': str(run.id), 'action': action}, user)

    def consume_until(self, stream, kind):
        for chunk in stream:
            payload = event(chunk)
            if payload and payload['type'] == kind:
                return payload
        self.fail(f'{kind} event missing')

    def test_pause_resume_and_stop_are_idempotent_and_terminal(self):
        run = MultiAgentRun.objects.create(room=self.room, initiator=self.profile)
        item = MultiAgentMessage.objects.create(room=self.room, run=run, content='已收到', status='streaming')
        for action, expected in [('pause', 'paused'), ('pause', 'paused'), ('resume', 'running'), ('stop', 'stopped'), ('resume', 'stopped')]:
            response = self.control(run, action)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data['run']['status'], expected)
        item.refresh_from_db(); run.refresh_from_db()
        self.assertEqual(item.content, '已收到')
        self.assertEqual(item.status, 'interrupted')
        self.assertIsNotNone(run.finished_at)

    def test_only_initiator_owner_or_staff_can_control(self):
        member = User.objects.create_user('run-member')
        member_profile = UserProfile.objects.create(user=member, can_configure_multi_agent=True)
        other = User.objects.create_user('other-member')
        UserProfile.objects.create(user=other, can_configure_multi_agent=True)
        admin = User.objects.create_user('run-admin', is_staff=True)
        run = MultiAgentRun.objects.create(room=self.room, initiator=member_profile)
        self.assertEqual(self.control(run, 'pause', other).status_code, 403)
        self.assertEqual(self.control(run, 'pause', member).status_code, 200)
        self.assertEqual(self.control(run, 'resume', self.owner).status_code, 200)
        self.assertEqual(self.control(run, 'stop', admin).status_code, 200)

    def test_invalid_action_and_room_mismatch_do_not_modify_run(self):
        run = MultiAgentRun.objects.create(room=self.room, initiator=self.profile)
        self.assertEqual(self.control(run, 'invalid').status_code, 400)
        other_room = MultiAgentRoom.objects.create(owner=self.profile, name='其他房间')
        other_run = MultiAgentRun.objects.create(room=other_room, initiator=self.profile)
        self.assertEqual(self.control(other_run, 'stop').status_code, 404)
        self.assertEqual(self.request(MultiAgentRunControlView, {'run_id': 'invalid', 'action': 'stop'}).status_code, 400)
        run.refresh_from_db(); self.assertEqual(run.status, 'running')

    def test_active_run_rejects_duplicate_messages(self):
        run = MultiAgentRun.objects.create(room=self.room, initiator=self.profile, status='paused')
        with patch('web.views.multi_agent.stream_chat_completion') as call:
            response = self.request(MultiAgentMessageView, {'message': '重复发送'})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['active_run']['id'], str(run.id))
        self.assertEqual(self.room.messages.count(), 0)
        call.assert_not_called()

    def test_config_edit_during_discussion_is_rejected_without_changing_agents(self):
        run = MultiAgentRun.objects.create(room=self.room, initiator=self.profile)
        response = self.request(MultiAgentRoomDetailView, {'participants': []}, method='patch')
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.room.participants.count(), 2)
        self.control(run, 'stop')
        self.assertEqual(self.request(MultiAgentRoomDetailView, {'name': '已修改'}, method='patch').status_code, 200)

    def test_expired_worker_run_is_released_without_removing_content(self):
        run = MultiAgentRun.objects.create(room=self.room, initiator=self.profile, lease_expires_at=now() - timedelta(seconds=1))
        item = MultiAgentMessage.objects.create(room=self.room, run=run, status='streaming', content='已保留')
        response = self.request(MultiAgentMessageView, method='get')
        run.refresh_from_db(); item.refresh_from_db()
        self.assertEqual(run.status, 'stopped'); self.assertEqual(item.status, 'interrupted')
        self.assertEqual(response.data['messages'][0]['content'], '已保留')
        self.assertIsNone(response.data['active_run'])

    def test_pause_holds_deltas_and_resume_continues_same_message(self):
        upstream = FakeResponse()
        with patch('web.views.multi_agent.stream_chat_completion', side_effect=lambda *args, **kwargs: (iter(['第一段', '第二段']), upstream)) as call:
            response = self.request(MultiAgentMessageView, {'message': '开始'})
            stream = iter(response.streaming_content)
            self.consume_until(stream, 'delta')
            run = self.room.runs.get()
            self.control(run, 'pause')
            # Force the first control check after the normal 200ms poll budget.
            time.sleep(.21)
            paused = self.consume_until(stream, 'run_state')
            self.assertEqual(paused['status'], 'paused')
            self.assertTrue(next(stream).startswith(b':'))  # heartbeat, no text
            message = self.room.messages.get(speaker_type='agent')
            self.assertEqual(message.content, '第一段')
            self.control(run, 'resume')
            time.sleep(.21)
            remaining = [event(chunk) for chunk in stream]
        message.refresh_from_db(); run.refresh_from_db()
        self.assertEqual(message.content, '第一段第二段')
        self.assertEqual(message.status, 'completed')
        self.assertEqual(run.status, 'completed')
        self.assertEqual(call.call_count, 2)
        self.assertTrue(any(item and item['type'] == 'done' for item in remaining))
        self.assertTrue(upstream.closed.is_set())

    def test_interrupt_retains_partial_text_and_prevents_next_agent(self):
        response_object = FakeResponse()
        with patch('web.views.multi_agent.stream_chat_completion', return_value=(iter(['保留这段', '不会出现']), response_object)) as call:
            response = self.request(MultiAgentMessageView, {'message': '开始'})
            stream = iter(response.streaming_content)
            self.consume_until(stream, 'delta')
            run = self.room.runs.get()
            self.control(run, 'stop'); time.sleep(.21)
            remaining = [event(chunk) for chunk in stream]
        item = self.room.messages.get(speaker_type='agent')
        self.assertEqual(item.content, '保留这段'); self.assertEqual(item.status, 'interrupted')
        self.assertEqual(call.call_count, 1)
        self.assertTrue(any(payload and payload['type'] == 'run_stopped' for payload in remaining))
        self.assertFalse(any(payload and payload['type'] == 'delta' for payload in remaining))
        self.assertTrue(response_object.closed.wait(1))

    def test_stop_before_first_token_never_calls_model(self):
        with patch('web.views.multi_agent.stream_chat_completion') as call:
            response = self.request(MultiAgentMessageView, {'message': '开始'})
            stream = iter(response.streaming_content)
            self.consume_until(stream, 'run_started')
            self.control(self.room.runs.get(), 'stop')
            remaining = [event(chunk) for chunk in stream]
        call.assert_not_called()
        self.assertEqual(self.room.messages.count(), 1)
        self.assertTrue(any(item and item['type'] == 'run_stopped' for item in remaining))

    def test_pause_at_last_speaker_boundary_waits_for_resume_before_done(self):
        self.room.agent_count = 1; self.room.save()
        with patch('web.views.multi_agent.stream_chat_completion', return_value=(iter(['已输出']), FakeResponse())):
            stream = iter(self.request(MultiAgentMessageView, {'message': '开始'}).streaming_content)
            self.consume_until(stream, 'agent_done')
            run = self.room.runs.get()
            self.control(run, 'pause')
            paused = self.consume_until(stream, 'run_state')
            self.assertEqual(paused['status'], 'paused')
            self.control(run, 'resume'); time.sleep(.21)
            remaining = [event(chunk) for chunk in stream]
        self.assertTrue(any(item and item['type'] == 'done' for item in remaining))
        run.refresh_from_db(); self.assertEqual(run.status, 'completed')

    def test_disconnecting_stream_preserves_partial_message_and_releases_room(self):
        with patch('web.views.multi_agent.stream_chat_completion', return_value=(iter(['断开前的内容', '未显示']), FakeResponse())):
            response = self.request(MultiAgentMessageView, {'message': '开始'})
            self.consume_until(iter(response.streaming_content), 'delta')
            response.close()
        item = self.room.messages.get(speaker_type='agent')
        self.assertEqual(item.content, '断开前的内容'); self.assertEqual(item.status, 'interrupted')
        self.assertEqual(self.room.runs.get().status, 'stopped')
        with patch('web.views.multi_agent.stream_chat_completion', side_effect=lambda *args, **kwargs: (iter(['新的讨论']), FakeResponse())):
            events = [event(chunk) for chunk in self.request(MultiAgentMessageView, {'message': '新问题'}).streaming_content]
        self.assertTrue(any(item and item['type'] == 'done' for item in events))

    def test_room_deletion_during_stream_stops_without_server_error(self):
        with patch('web.views.multi_agent.stream_chat_completion', return_value=(iter(['部分内容']), FakeResponse())):
            response = self.request(MultiAgentMessageView, {'message': '开始'})
            stream = iter(response.streaming_content)
            self.consume_until(stream, 'delta')
            self.assertEqual(self.request(MultiAgentRoomDetailView, method='delete').status_code, 200)
            time.sleep(.21)
            remaining = [event(chunk) for chunk in stream]
        self.assertTrue(any(item and item['type'] == 'run_stopped' for item in remaining))
        self.assertFalse(MultiAgentRun.objects.exists())


class UpstreamPumpTests(SimpleTestCase):
    def test_stop_does_not_wait_for_stalled_first_token(self):
        entered, release = threading.Event(), threading.Event()
        response = FakeResponse()

        def source():
            entered.set(); release.wait(2)
            return iter(['late token']), response

        pump = UpstreamPump(source)
        self.assertTrue(entered.wait(1))

        class StopController:
            def wait(self, force=False):
                raise DiscussionStopped()
                yield

        start = time.monotonic()
        with self.assertRaises(DiscussionStopped):
            next(pump.events(StopController()))
        pump.close()
        self.assertLess(time.monotonic() - start, .5)
        release.set(); pump.thread.join(2)
        self.assertTrue(response.closed.is_set())
        self.assertTrue(pump.items.empty())

    def test_pause_buffer_is_bounded_and_cancel_unblocks_worker(self):
        response = FakeResponse()
        pump = UpstreamPump(lambda: (iter(['chunk'] * 10000), response))
        time.sleep(.05)
        self.assertLessEqual(pump.items.qsize(), 16)
        pump.close(); pump.thread.join(1)
        self.assertFalse(pump.thread.is_alive())
        self.assertTrue(response.closed.wait(1))
