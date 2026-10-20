"""Shared listening uses a server clock, not a browser elected as playback host.

Only small state packets are polled. Tracks/queue are included after a revision
change; lyrics are fetched separately. Conditional writes prevent two listeners
advancing the same song twice, including across Gunicorn workers.
"""
import math
import random
import uuid
from datetime import timedelta

from django.db import transaction
from django.db.models import Count, Q, F
from django.shortcuts import get_object_or_404
from django.utils.timezone import now
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.listening import PLAYBACK_MODES, ListeningEntry, ListeningMember, ListeningRoom
from web.models.music import Song
from web.models.user import UserProfile


class RoomConflict(Exception):
    pass


def _identifier(value):
    try:
        parsed = int(value)
        if parsed <= 0 or isinstance(value, bool):
            raise ValueError()
        return parsed
    except (ValueError, TypeError, OverflowError):
        raise ValidationError({'result': '歌曲或队列编号无效'})


def _position(room, at):
    elapsed = max(0, (at - room.position_updated_at).total_seconds()) if room.is_playing else 0
    return max(0, room.position + elapsed)


def _entries(room):
    return list(room.entries.select_related('song__uploader__user', 'requested_by__user'))


def _select(room, entries, direction=1, ended=False):
    if not entries:
        room.current_entry = None
        room.position = 0
        room.is_playing = False
        return
    index = next((i for i, entry in enumerate(entries) if entry.id == room.current_entry_id), -1)
    if ended and room.mode == 'repeat-one' and index >= 0:
        target = index
    elif room.mode == 'shuffle':
        ids = [entry.id for entry in entries]
        if not room.playback_history or room.playback_history[min(room.history_index, len(room.playback_history) - 1)] != room.current_entry_id:
            room.playback_history = [room.current_entry_id] if room.current_entry_id in ids else []
            room.history_index = max(0, len(room.playback_history) - 1)
        if direction < 0 and room.playback_history:
            room.history_index = max(0, room.history_index - 1)
            chosen = room.playback_history[room.history_index]
            if chosen not in ids:
                chosen = room.current_entry_id
        elif room.history_index + 1 < len(room.playback_history):
            room.history_index += 1
            chosen = room.playback_history[room.history_index]
            if chosen not in ids:
                chosen = ids[0]
        else:
            room.shuffle_pool = [item for item in room.shuffle_pool if item in ids and item != room.current_entry_id]
            if not room.shuffle_pool:
                room.shuffle_pool = [item for item in ids if item != room.current_entry_id]
                random.shuffle(room.shuffle_pool)
            chosen = room.shuffle_pool.pop() if room.shuffle_pool else ids[0]
            room.playback_history = (room.playback_history + [chosen])[-500:]
            room.history_index = len(room.playback_history) - 1
        target = ids.index(chosen)
    elif room.mode == 'sequence' and index + direction >= len(entries):
        room.position = float(room.current_entry.song.duration) if room.current_entry else 0
        room.is_playing = False
        return
    elif room.mode == 'sequence':
        target = max(0, index + direction)
    else:
        target = (index + direction) % len(entries)
    room.current_entry = entries[target]
    room.position = 0


def _advance_elapsed(room, at):
    """Advance even when nobody has the music page open or a tab is suspended."""
    if not room.is_playing:
        return False
    if room.current_entry_id:
        length = room.current_entry.song.duration
        if not length or _position(room, at) < length:
            return False
    entries = _entries(room)
    if not room.current_entry_id or not any(e.id == room.current_entry_id for e in entries):
        _select(room, entries)
        room.position_updated_at = at
        return True
    elapsed = _position(room, at)
    changed = False
    # Skip whole cycles efficiently after a long absence.
    if room.mode == 'repeat-all' and entries and all(e.song.duration > 0 for e in entries):
        cycle = sum(e.song.duration for e in entries)
        if elapsed >= cycle:
            elapsed %= cycle
            changed = True
    if room.mode == 'repeat-one' and room.current_entry.song.duration > 0 and elapsed >= room.current_entry.song.duration:
        room.position = elapsed % room.current_entry.song.duration
        room.position_updated_at = at
        return True
    for _ in range(400):
        length = room.current_entry.song.duration if room.current_entry else 0
        if not length or elapsed < length or not room.is_playing:
            break
        elapsed -= length
        _select(room, entries, ended=True)
        changed = True
    if changed:
        if room.is_playing:
            room.position = elapsed
        room.position_updated_at = at
    return changed


def _save(room, expected, at):
    values = {name: getattr(room, name) for name in ('name', 'mode', 'current_entry_id', 'is_playing', 'position', 'position_updated_at', 'shuffle_pool', 'playback_history', 'history_index')}
    values.update(revision=expected + 1, updated_at=at)
    if ListeningRoom.objects.filter(id=room.id, revision=expected).update(**values) != 1:
        raise RoomConflict()
    room.revision = expected + 1
    room.updated_at = at


def _room(room_id):
    return get_object_or_404(ListeningRoom.objects.select_related('owner__user', 'current_entry__song'), id=room_id)


def _snapshot(room, full=True, at=None):
    at = at or now()
    state = {'id': room.id, 'name': room.name, 'owner_id': room.owner.user_id,
             'owner_name': room.owner.user.username, 'mode': room.mode, 'revision': room.revision,
             'current_entry_id': room.current_entry_id, 'is_playing': room.is_playing,
             'position': _position(room, at), 'server_time': at.timestamp()}
    members = room.members.filter(last_seen_at__gte=at - timedelta(seconds=45)).select_related('user__user')
    state['members'] = [{'id': m.user.user_id, 'username': m.user.user.username} for m in members[:50]]
    state['online_count'] = members.count()
    if full:
        state['queue'] = [{'id': e.id, 'requested_by': e.requested_by.user_id if e.requested_by else None,
                           'requested_by_name': e.requested_by.user.username if e.requested_by else '已注销用户',
                           'song': {'id': e.song_id, 'title': e.song.title, 'artist': e.song.artist,
                                    'album': e.song.album, 'duration': e.song.duration,
                                    'audio': e.song.audio.url if e.song.audio else None,
                                    'cover': e.song.cover.url if e.song.cover else None,
                                    'uploader': {'id': e.song.uploader.user_id, 'username': e.song.uploader.user.username}}}
                          for e in _entries(room)]
    return state


def _tick(room_id):
    try:
        room = _room(room_id)
        at = now()
        if _advance_elapsed(room, at):
            _save(room, room.revision, at)
        return room
    except RoomConflict:
        return _room(room_id)


def _member(request, room):
    member = get_object_or_404(ListeningMember, room=room, user__user=request.user)
    at = now()
    # Heartbeats are throttled to avoid a database write for every poll.
    if member.last_seen_at < at - timedelta(seconds=10):
        ListeningMember.objects.filter(id=member.id).update(last_seen_at=at)
    return member


class ListeningRoomListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        rooms = ListeningRoom.objects.select_related('owner__user').annotate(
            online_count=Count('members', filter=Q(members__last_seen_at__gte=now() - timedelta(seconds=45))))[:50]
        return Response({'result': 'success', 'rooms': [
            {'id': r.id, 'name': r.name, 'owner_id': r.owner.user_id, 'owner_name': r.owner.user.username,
             'online_count': r.online_count, 'is_playing': r.is_playing} for r in rooms]})

    def post(self, request):
        name = str(request.data.get('name') or '').strip()
        if not name or len(name) > 100:
            return Response({'result': '房间名称须为1至100个字符'}, status=400)
        profile = get_object_or_404(UserProfile, user=request.user)
        with transaction.atomic():
            room = ListeningRoom.objects.create(owner=profile, name=name)
            ListeningMember.objects.create(room=room, user=profile)
        return Response({'result': 'success', 'state': _snapshot(room)}, status=201)


class ListeningRoomDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, room_id):
        room = _room(room_id)
        _member(request, room)
        room = _tick(room_id)
        full = str(request.query_params.get('since', '')) != str(room.revision)
        return Response({'result': 'success', 'state': _snapshot(room, full=full)})

    def delete(self, request, room_id):
        room = _room(room_id)
        if room.owner.user_id != request.user.id and not request.user.is_staff:
            return Response({'result': '只有房主可以删除一起听房间'}, status=403)
        room.delete()
        return Response({'result': 'success'})


class ListeningRoomJoinView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, room_id):
        room = _tick(room_id)
        profile = get_object_or_404(UserProfile, user=request.user)
        ListeningMember.objects.update_or_create(room=room, user=profile, defaults={'last_seen_at': now()})
        return Response({'result': 'success', 'state': _snapshot(room)})

    def delete(self, request, room_id):
        ListeningMember.objects.filter(room_id=room_id, user__user=request.user).delete()
        return Response({'result': 'success'})


class ListeningRoomControlView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, room_id):
        room = _room(room_id)
        member = _member(request, room)
        try:
            with transaction.atomic():
                # Acquire the write lock before reading inside the transaction.
                # This works with SQLite as well as row locks on PostgreSQL,
                # and avoids read-to-write lock upgrades between Gunicorn workers.
                revision = request.data.get('revision')
                if not isinstance(revision, int) or isinstance(revision, bool) or not ListeningRoom.objects.filter(
                        id=room_id, revision=revision).update(revision=F('revision')):
                    raise RoomConflict()
                room = _room(room_id)
                expected = room.revision
                if request.data.get('revision') != expected:
                    raise RoomConflict()
                action = request.data.get('action')
                at = now()
                if action == 'enqueue':
                    try:
                        request_id = uuid.UUID(str(request.data.get('request_id')))
                    except (ValueError, TypeError, AttributeError):
                        return Response({'result': '点歌请求编号无效'}, status=400)
                    if room.entries.filter(request_id=request_id).exists():
                        return Response({'result': 'success', 'state': _snapshot(room)})
                    song_ids = request.data.get('song_ids', [request.data.get('song_id')])
                    if not isinstance(song_ids, list) or not 1 <= len(song_ids) <= 200:
                        return Response({'result': '每次须点播1至200首歌曲'}, status=400)
                    song_ids = [_identifier(item) for item in song_ids]
                    if room.entries.count() + len(song_ids) > 200:
                        return Response({'result': '房间队列最多200首，请先移除歌曲'}, status=400)
                    songs = {song.id: song for song in Song.objects.filter(id__in=song_ids)}
                    if any(song_id not in songs for song_id in song_ids):
                        return Response({'result': '部分歌曲已被删除，请刷新音乐库'}, status=404)
                    position = (room.entries.order_by('-position').values_list('position', flat=True).first() or 0) + 1
                    for index, song_id in enumerate(song_ids):
                        entry = ListeningEntry.objects.create(room=room, song=songs[song_id], requested_by=member.user,
                            request_id=request_id if index == 0 else uuid.uuid5(request_id, str(index)), position=position + index)
                        if not room.current_entry_id:
                            room.current_entry = entry
                            room.position = 0
                            room.position_updated_at = at
                elif action in ('play', 'pause', 'seek', 'next', 'previous', 'ended', 'select', 'mode', 'remove', 'metadata'):
                    previous_entry = room.current_entry_id
                    advanced = _advance_elapsed(room, at)
                    if action == 'ended' and advanced and request.data.get('entry_id') == previous_entry:
                        _save(room, expected, at)
                        return Response({'result': 'success', 'state': _snapshot(room)})
                    room.position = _position(room, at)
                    room.position_updated_at = at
                    entries = _entries(room)
                    if action == 'play':
                        if not room.current_entry_id:
                            _select(room, entries)
                        if room.current_entry and room.current_entry.song.duration and room.position >= room.current_entry.song.duration:
                            room.position = 0
                        room.is_playing = bool(room.current_entry_id)
                    elif action == 'pause':
                        room.is_playing = False
                    elif action == 'seek':
                        try:
                            position = float(request.data.get('position'))
                        except (TypeError, ValueError):
                            position = -1
                        length = room.current_entry.song.duration if room.current_entry else 0
                        if not math.isfinite(position) or position < 0 or position > (length or 86400) or not room.current_entry:
                            return Response({'result': '播放进度无效'}, status=400)
                        room.position = position
                    elif action in ('next', 'previous', 'ended'):
                        if action == 'ended':
                            # A stale ended event must never skip the new song.
                            if request.data.get('entry_id') != room.current_entry_id:
                                raise RoomConflict()
                            if not room.is_playing:
                                return Response({'result': 'success', 'state': _snapshot(room)})
                            length = room.current_entry.song.duration if room.current_entry else 0
                            if length and room.position < length - 2:
                                return Response({'result': '歌曲尚未播放结束'}, status=400)
                        _select(room, entries, direction=-1 if action == 'previous' else 1, ended=action == 'ended')
                        if action != 'ended' and room.current_entry_id and not (room.mode == 'sequence' and room.position > 0):
                            room.is_playing = True
                    elif action == 'select':
                        room.current_entry = get_object_or_404(ListeningEntry, id=_identifier(request.data.get('entry_id')), room=room)
                        room.position = 0
                        room.is_playing = True
                        room.shuffle_pool = []
                        room.playback_history = [room.current_entry_id]
                        room.history_index = 0
                    elif action == 'mode':
                        if request.data.get('mode') not in dict(PLAYBACK_MODES):
                            return Response({'result': '播放模式无效'}, status=400)
                        room.mode = request.data['mode']
                        room.shuffle_pool = []
                        room.playback_history = [room.current_entry_id] if room.current_entry_id else []
                        room.history_index = 0
                    elif action == 'remove':
                        entry = get_object_or_404(ListeningEntry, id=_identifier(request.data.get('entry_id')), room=room)
                        if room.owner.user_id != request.user.id and entry.requested_by_id != member.user_id:
                            return Response({'result': '只能移除自己点的歌曲，房主可管理全部歌曲'}, status=403)
                        if entry.id == room.current_entry_id:
                            remaining = [e for e in entries if e.id != entry.id]
                            # Select the following surviving entry before deleting the current one.
                            idx = next(i for i, e in enumerate(entries) if e.id == entry.id)
                            room.current_entry = remaining[min(idx, len(remaining) - 1)] if remaining else None
                            room.position = 0
                            room.is_playing = bool(room.current_entry_id) and room.is_playing
                        removed_id = entry.id
                        entry.delete()
                        room.shuffle_pool = [item for item in room.shuffle_pool if item != removed_id]
                        room.playback_history = [room.current_entry_id] if room.current_entry_id else []
                        room.history_index = 0
                    elif action == 'metadata':
                        try:
                            length = float(request.data.get('duration'))
                        except (TypeError, ValueError):
                            length = 0
                        if request.data.get('entry_id') != room.current_entry_id or not math.isfinite(length) or not 0 < length <= 86400:
                            return Response({'result': '音频时长无效'}, status=400)
                        if room.current_entry.song.duration == 0:
                            Song.objects.filter(id=room.current_entry.song_id, duration=0).update(duration=math.ceil(length))
                else:
                    return Response({'result': '不支持的播放操作'}, status=400)
                _save(room, expected, at)
                return Response({'result': 'success', 'state': _snapshot(room)})
        except RoomConflict:
            return Response({'result': '房间状态已更新，已同步最新状态，请重试', 'state': _snapshot(_room(room_id))}, status=409)
