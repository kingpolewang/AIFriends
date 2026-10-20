"""Run with: python manage.py test web.test_listening (uses a test database)."""
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils.timezone import now
from rest_framework.test import APIRequestFactory, force_authenticate

from web.models.listening import ListeningEntry, ListeningMember, ListeningRoom
from web.models.music import Song
from web.models.user import UserProfile
from web.views.listening import ListeningRoomListView, ListeningRoomDetailView, ListeningRoomJoinView, ListeningRoomControlView, RoomConflict
from web.views.music import SongDetailView


class ListeningRoomTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.at = now()
        self.owner = User.objects.create_user('room-owner')
        self.listener = User.objects.create_user('listener')
        self.outsider = User.objects.create_user('outsider')
        self.profiles = {u.id: UserProfile.objects.create(user=u) for u in (self.owner, self.listener, self.outsider)}
        self.a = Song.objects.create(uploader=self.profiles[self.owner.id], title='First', duration=10, audio='music/a.mp3', lyrics='long lyrics ' * 1000)
        self.b = Song.objects.create(uploader=self.profiles[self.owner.id], title='Second', duration=20, audio='music/b.mp3')
        self.c = Song.objects.create(uploader=self.profiles[self.owner.id], title='Third', duration=30, audio='music/c.mp3')
        self.room = ListeningRoom.objects.create(owner=self.profiles[self.owner.id], name='一起听')
        for user in (self.owner, self.listener):
            ListeningMember.objects.create(room=self.room, user=self.profiles[user.id])

    def request(self, view, method='post', data=None, user=None, at=None, room_id=True):
        request = getattr(self.factory, method)('/api/music/rooms/', data or {}, format='json')
        force_authenticate(request, user=user or self.listener)
        with patch('web.views.listening.now', return_value=at or self.at):
            return view.as_view()(request, **({'room_id': self.room.id} if room_id else {}))

    def control(self, action, user=None, at=None, **values):
        self.room.refresh_from_db()
        return self.request(ListeningRoomControlView, data={'action': action, 'revision': self.room.revision, **values}, user=user, at=at)

    def enqueue(self, song, user=None, request_id=None):
        return self.control('enqueue', user=user, song_id=song.id, request_id=str(request_id or uuid.uuid4()))

    def start_pair(self):
        self.enqueue(self.a)
        self.enqueue(self.b)
        self.control('play')

    def test_every_joined_user_can_request_and_play(self):
        response = self.enqueue(self.a)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['state']['queue'][0]['requested_by'], self.listener.id)
        self.assertFalse(response.data['state']['is_playing'])
        self.assertTrue(self.control('play').data['state']['is_playing'])

    def test_join_and_leave_presence(self):
        response = self.request(ListeningRoomJoinView, user=self.outsider)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['state']['online_count'], 3)
        self.request(ListeningRoomJoinView, method='delete', user=self.outsider)
        self.assertFalse(self.room.members.filter(user__user=self.outsider).exists())

    def test_nonmember_cannot_read_or_control_room(self):
        self.assertEqual(self.request(ListeningRoomDetailView, method='get', user=self.outsider).status_code, 404)
        self.assertEqual(self.control('play', user=self.outsider).status_code, 404)

    def test_room_creator_can_delete_without_deleting_music(self):
        self.enqueue(self.a)
        self.assertEqual(self.request(ListeningRoomDetailView, method='delete').status_code, 403)
        self.assertEqual(self.request(ListeningRoomDetailView, method='delete', user=self.owner).status_code, 200)
        self.assertTrue(Song.objects.filter(id=self.a.id).exists())
        self.assertFalse(ListeningEntry.objects.exists())

    def test_pause_uses_server_clock_and_resume_preserves_progress(self):
        self.start_pair()
        state = self.control('pause', at=self.at + timedelta(seconds=4)).data['state']
        self.assertEqual(state['position'], 4)
        state = self.control('play', at=self.at + timedelta(seconds=9)).data['state']
        self.assertEqual(state['position'], 4)

    def test_seek_is_shared_and_rejects_nonfinite_or_out_of_range_values(self):
        self.start_pair()
        self.assertEqual(self.control('seek', position=6).data['state']['position'], 6)
        for value in (-1, 1000, 'nan', 'inf', None):
            self.assertEqual(self.control('seek', position=value).status_code, 400)

    def test_server_advances_without_a_browser_ended_event(self):
        self.start_pair()
        state = self.request(ListeningRoomDetailView, method='get', at=self.at + timedelta(seconds=12)).data['state']
        self.assertEqual(state['current_entry_id'], self.room.entries.get(song=self.b).id)
        self.assertEqual(state['position'], 2)

    def test_sequence_stops_after_final_song(self):
        self.start_pair()
        self.control('mode', mode='sequence')
        state = self.request(ListeningRoomDetailView, method='get', at=self.at + timedelta(seconds=35)).data['state']
        self.assertFalse(state['is_playing'])
        self.assertEqual(state['position'], 20)

    def test_repeat_all_skips_complete_cycles(self):
        self.start_pair()
        state = self.request(ListeningRoomDetailView, method='get', at=self.at + timedelta(seconds=65)).data['state']
        self.assertEqual(state['current_entry_id'], self.room.entries.get(song=self.a).id)
        self.assertEqual(state['position'], 5)

    def test_repeat_one_repeats_but_manual_next_can_change_track(self):
        self.start_pair()
        self.control('mode', mode='repeat-one')
        state = self.request(ListeningRoomDetailView, method='get', at=self.at + timedelta(seconds=23)).data['state']
        self.assertEqual(state['current_entry_id'], self.room.entries.get(song=self.a).id)
        self.assertEqual(state['position'], 3)
        state = self.control('next', at=self.at + timedelta(seconds=23)).data['state']
        self.assertEqual(state['current_entry_id'], self.room.entries.get(song=self.b).id)

    def test_shuffle_covers_cycle_and_previous_returns_to_history(self):
        self.start_pair()
        self.enqueue(self.c)
        self.control('mode', mode='shuffle')
        first = self.room.entries.get(song=self.a).id
        second = self.control('next').data['state']['current_entry_id']
        third = self.control('next').data['state']['current_entry_id']
        self.assertEqual(len({first, second, third}), 3)
        self.assertEqual(self.control('previous').data['state']['current_entry_id'], second)
        self.assertEqual(self.control('next').data['state']['current_entry_id'], third)

    def test_stale_ended_event_does_not_skip_two_tracks(self):
        self.start_pair()
        self.room.refresh_from_db()
        old = self.room.revision
        first = self.room.current_entry_id
        self.request(ListeningRoomDetailView, method='get', at=self.at + timedelta(seconds=11))
        response = self.request(ListeningRoomControlView, data={'action': 'ended', 'revision': old, 'entry_id': first}, at=self.at + timedelta(seconds=11))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['state']['current_entry_id'], self.room.entries.get(song=self.b).id)

    def test_ended_for_unknown_duration_advances_once(self):
        self.a.duration = 0
        self.a.save()
        self.start_pair()
        self.room.refresh_from_db()
        first, revision = self.room.current_entry_id, self.room.revision
        response = self.control('ended', entry_id=first)
        self.assertEqual(response.data['state']['current_entry_id'], self.room.entries.get(song=self.b).id)
        response = self.request(ListeningRoomControlView, data={'action': 'ended', 'entry_id': first, 'revision': revision})
        self.assertEqual(response.status_code, 409)

    def test_first_ended_event_commits_server_advance_instead_of_restarting_old_song(self):
        self.start_pair()
        self.room.refresh_from_db()
        first = self.room.current_entry_id
        response = self.control('ended', entry_id=first, at=self.at + timedelta(seconds=10))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['state']['current_entry_id'], self.room.entries.get(song=self.b).id)

    def test_poll_omits_queue_and_lyrics_when_unchanged(self):
        self.enqueue(self.a)
        self.room.refresh_from_db()
        state = self.request(ListeningRoomDetailView, method='get', data={'since': self.room.revision}).data['state']
        self.assertNotIn('queue', state)
        full = self.request(ListeningRoomDetailView, method='get').data['state']
        self.assertNotIn('lyrics', full['queue'][0]['song'])

    def test_request_id_prevents_duplicate_song_requests(self):
        key = uuid.uuid4()
        self.enqueue(self.a, request_id=key)
        self.enqueue(self.a, request_id=key)
        self.assertEqual(self.room.entries.count(), 1)

    def test_playlist_is_added_in_order_in_one_request(self):
        response = self.control('enqueue', song_ids=[self.b.id, self.a.id], request_id=str(uuid.uuid4()))
        self.assertEqual([e['song']['id'] for e in response.data['state']['queue']], [self.b.id, self.a.id])

    def test_only_requester_or_owner_can_remove_request(self):
        self.enqueue(self.a)
        entry = self.room.entries.first()
        self.request(ListeningRoomJoinView, user=self.outsider)
        self.assertEqual(self.control('remove', entry_id=entry.id, user=self.outsider).status_code, 403)
        state = self.control('remove', entry_id=entry.id, user=self.owner).data['state']
        self.assertIsNone(state['current_entry_id'])
        self.assertEqual(state['queue'], [])

    def test_conflict_rolls_back_inserted_request(self):
        with patch('web.views.listening._save', side_effect=RoomConflict):
            self.assertEqual(self.enqueue(self.a).status_code, 409)
        self.assertEqual(self.room.entries.count(), 0)

    def test_audio_metadata_can_fill_missing_duration(self):
        self.a.duration = 0
        self.a.save()
        self.enqueue(self.a)
        self.room.refresh_from_db()
        self.assertEqual(self.control('metadata', entry_id=self.room.current_entry_id, duration=12.3).status_code, 200)
        self.a.refresh_from_db()
        self.assertEqual(self.a.duration, 13)

    def test_invalid_song_and_mode_inputs_are_rejected(self):
        self.assertEqual(self.control('enqueue', song_id='bad', request_id=str(uuid.uuid4())).status_code, 400)
        self.assertEqual(self.control('mode', mode='invalid').status_code, 400)

    def test_removing_uploaded_song_invalidates_room_queue(self):
        self.enqueue(self.a)
        self.room.refresh_from_db()
        revision = self.room.revision
        request = self.factory.delete('/api/music/songs/')
        force_authenticate(request, user=self.owner)
        response = SongDetailView.as_view()(request, song_id=self.a.id)
        self.assertEqual(response.status_code, 200)
        self.room.refresh_from_db()
        self.assertGreater(self.room.revision, revision)
        self.assertFalse(self.room.entries.exists())
