from web.services.image_inputs import image_input
from rest_framework.permissions import AllowAny
from rest_framework.throttling import AnonRateThrottle
from django.db.models import Count, Max
from django.db.models import Q, F
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.timezone import now
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.music import Playlist, PlaylistSong, Song
from web.models.listening import ListeningRoom
from web.models.user import UserProfile
from web.views.utils.photo import delete_stored_file, file_snapshot
from web.services.search import pagination, search_query, search_rows


def _song(song, request=None, *, include_lyrics=True):
    can_edit = bool(request and request.user.is_authenticated and song.uploader.user_id == request.user.id)
    data = {
        'id': song.id, 'title': song.title, 'artist': song.artist, 'album': song.album,
        'genre': song.genre, 'audio': song.audio.url if song.audio else None,
        'cover': song.cover.url if song.cover else None, 'duration': song.duration,
        'play_count': song.play_count, 'uploader_id': song.uploader.user_id,
        'uploader': {'id': song.uploader.user_id, 'username': song.uploader.user.username, 'photo': song.uploader.photo.url if song.uploader.photo else None},
        'can_edit': can_edit,
        'created_at': song.created_at.isoformat(),
        'updated_at': song.updated_at.isoformat(),
    }
    if include_lyrics:
        data['lyrics'] = song.lyrics
    return data


def _playlist(playlist, request=None, *, summary=False):
    songs = [] if summary else list(PlaylistSong.objects.filter(playlist=playlist).select_related('song__uploader__user').defer('song__lyrics'))
    return {
        'id': playlist.id, 'name': playlist.name, 'description': playlist.description,
        'cover': playlist.cover.url if playlist.cover else None,
        'is_public': playlist.is_public, 'song_count': (getattr(playlist, 'track_count', None) if summary else len(songs)), 'songs_loaded': not summary,
        'songs': [_song(item.song, request, include_lyrics=False) for item in songs],
        'owner_id': playlist.owner.user_id, 'owner_name': playlist.owner.user.username,
    }


class SongListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            query = search_query(request.query_params.get('q'))
            offset, size = pagination(request.query_params, default=30)
        except ValueError as error:
            return Response({'result': str(error)}, status=400)
        genre = request.query_params.get('genre', '').strip()
        songs = search_rows(Song.objects.select_related('uploader__user'), query,
            {'title': 30, 'artist': 15, 'album': 8, 'genre': 4, 'lyrics': 1, 'uploader__user__username': 4}, primary='title')
        if genre:
            songs = songs.filter(genre__iexact=genre)
        sort = request.query_params.get('sort', 'relevance' if query else 'latest')
        order = ['-search_rank', '-created_at', '-id'] if query and sort == 'relevance' else ['-play_count' if sort == 'popular' else '-created_at', '-id']
        songs = list(songs.defer('lyrics').order_by(*order)[offset:offset + size + 1])
        return Response({'result': 'success', 'songs': [_song(song, request, include_lyrics=False) for song in songs[:size]],
                         'has_more': len(songs) > size, 'query': query})

    def post(self, request):
        audio = request.FILES.get('audio')
        if not audio:
            return Response({'result': '音频文件不能为空'}, status=400)
        if audio.size > 100 * 1024 * 1024:
            return Response({'result': '音频文件不能超过100MB'}, status=400)
        allowed_types = {'audio/mpeg', 'audio/mp3', 'audio/wav', 'audio/x-wav', 'audio/wave', 'audio/ogg', 'audio/mp4', 'audio/x-m4a', 'audio/aac', 'audio/flac', 'application/ogg'}
        allowed_ext = {'mp3', 'wav', 'ogg', 'oga', 'm4a', 'aac', 'flac'}
        extension = audio.name.rsplit('.', 1)[-1].lower() if '.' in audio.name else ''
        if extension not in allowed_ext and audio.content_type not in allowed_types:
            return Response({'result': '仅支持 MP3、WAV、OGG、M4A、AAC、FLAC 音频'}, status=400)
        cover = image_input(request, 'cover')
        if cover and not isinstance(cover, str) and not (cover.content_type or '').startswith('image/'):
            return Response({'result': '封面必须是图片文件'}, status=400)
        title = str(request.data.get('title') or '').strip() or audio.name.rsplit('.', 1)[0]
        if len(title) > 120:
            return Response({'result': '歌曲标题不能超过120个字符'}, status=400)
        try:
            duration = max(0, int(request.data.get('duration', 0) or 0))
        except (TypeError, ValueError):
            duration = 0
        profile = get_object_or_404(UserProfile, user=request.user)
        lyrics = str(request.data.get('lyrics') or '')
        lyrics_file = request.FILES.get('lyrics_file')
        if lyrics_file:
            if lyrics_file.size > 2 * 1024 * 1024:
                return Response({'result': '歌词文件不能超过2MB'}, status=400)
            try:
                lyrics = lyrics_file.read().decode('utf-8-sig')
            except UnicodeDecodeError:
                return Response({'result': '歌词文件必须使用 UTF-8 编码'}, status=400)
        lyrics = lyrics[:100000]
        with transaction.atomic():
            song = Song.objects.create(
                uploader=profile, title=title, artist=str(request.data.get('artist') or '').strip() or '未知艺术家',
                album=str(request.data.get('album') or '').strip(), genre=str(request.data.get('genre') or '').strip(),
                duration=duration, audio=audio, cover=cover, lyrics=lyrics,
            )
        return Response({'result': 'success', 'song': _song(song, request)}, status=201)


class SongDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, song_id):
        song = get_object_or_404(Song.objects.select_related('uploader__user'), id=song_id)
        return Response({'result': 'success', 'song': _song(song, request)})

    def delete(self, request, song_id):
        song = get_object_or_404(Song, id=song_id)
        if song.uploader.user_id != request.user.id:
            return Response({'result': '只有上传者可以删除歌曲'}, status=403)
        audio_name, audio_storage = file_snapshot(song.audio)
        cover_name, cover_storage = file_snapshot(song.cover)
        room_ids = list(song.listening_entries.values_list('room_id', flat=True).distinct())
        song.delete()
        ListeningRoom.objects.filter(id__in=room_ids).update(revision=F('revision') + 1, updated_at=now())
        delete_stored_file(audio_name, storage=audio_storage, model=Song, field_name='audio')
        delete_stored_file(cover_name, storage=cover_storage, model=Song, field_name='cover')
        return Response({'result': 'success'})

    def patch(self, request, song_id):
        song = get_object_or_404(Song.objects.select_related('uploader__user'), id=song_id)
        if song.uploader.user_id != request.user.id:
            return Response({'result': '只有上传者可以修改歌曲信息'}, status=403)
        new_audio = request.FILES.get('audio')
        new_cover = image_input(request, 'cover')
        if new_audio:
            allowed_types = {'audio/mpeg', 'audio/mp3', 'audio/wav', 'audio/x-wav', 'audio/wave', 'audio/ogg', 'audio/mp4', 'audio/x-m4a', 'audio/aac', 'audio/flac', 'application/ogg'}
            allowed_ext = {'mp3', 'wav', 'ogg', 'oga', 'm4a', 'aac', 'flac'}
            extension = new_audio.name.rsplit('.', 1)[-1].lower() if '.' in new_audio.name else ''
            if new_audio.size > 100 * 1024 * 1024 or (extension not in allowed_ext and new_audio.content_type not in allowed_types):
                return Response({'result': '仅支持不超过100MB的 MP3、WAV、OGG、M4A、AAC、FLAC 音频'}, status=400)
        if new_cover and not isinstance(new_cover, str) and not (new_cover.content_type or '').startswith('image/'):
            return Response({'result': '封面必须是图片文件'}, status=400)
        old_audio_name, old_audio_storage = file_snapshot(song.audio) if new_audio else (None, None)
        old_cover_name, old_cover_storage = file_snapshot(song.cover) if new_cover else (None, None)
        for field in ('title', 'artist', 'album', 'genre'):
            if field in request.data:
                value = str(request.data.get(field) or '').strip()
                if field == 'title' and not value:
                    return Response({'result': '歌曲标题不能为空'}, status=400)
                setattr(song, field, value[:120 if field != 'genre' else 40])
        if 'lyrics' in request.data:
            song.lyrics = str(request.data.get('lyrics') or '')[:100000]
        lyrics_file = request.FILES.get('lyrics_file')
        if lyrics_file:
            if lyrics_file.size > 2 * 1024 * 1024:
                return Response({'result': '歌词文件不能超过2MB'}, status=400)
            try:
                song.lyrics = lyrics_file.read().decode('utf-8-sig')[:100000]
            except UnicodeDecodeError:
                return Response({'result': '歌词文件必须使用 UTF-8 编码'}, status=400)
        if new_audio:
            song.audio = new_audio
        if new_cover:
            song.cover = new_cover
        song.updated_at = now()
        song.save()
        ListeningRoom.objects.filter(entries__song=song).update(revision=F('revision') + 1, updated_at=now())
        if new_audio:
            delete_stored_file(old_audio_name, storage=old_audio_storage, model=Song, field_name='audio', instance=song)
        if new_cover:
            delete_stored_file(old_cover_name, storage=old_cover_storage, model=Song, field_name='cover', instance=song)
        return Response({'result': 'success', 'song': _song(song, request)})


class SongPlayView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, song_id):
        song = get_object_or_404(Song, id=song_id)
        Song.objects.filter(id=song.id).update(play_count=F('play_count') + 1)
        return Response({'result': 'success', 'play_count': song.play_count + 1})


class PlaylistListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        playlists = Playlist.objects.filter(Q(owner__user=request.user) | Q(is_public=True)).select_related('owner__user').annotate(track_count=Count('songs'))
        if request.query_params.get('scope') == 'mine':
            playlists = playlists.filter(owner__user=request.user)
        if request.query_params.get('scope') == 'public':
            playlists = playlists.filter(is_public=True)
        playlists = playlists[:100]
        return Response({'result': 'success', 'playlists': [_playlist(item, request, summary=request.query_params.get('summary') == '1') for item in playlists]})

    def post(self, request):
        name = request.data.get('name', '').strip()
        if not name:
            return Response({'result': '歌单名称不能为空'}, status=400)
        profile = get_object_or_404(UserProfile, user=request.user)
        playlist = Playlist.objects.create(owner=profile, name=name[:80], description=request.data.get('description', '').strip()[:240], is_public=str(request.data.get('is_public', '')).lower() in ('1', 'true', 'yes'))
        return Response({'result': 'success', 'playlist': _playlist(playlist, request)}, status=201)


class PlaylistDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, playlist_id):
        playlist = get_object_or_404(Playlist.objects.select_related('owner__user').filter(Q(owner__user=request.user) | Q(is_public=True)), pk=playlist_id)
        return Response({'result': 'success', 'playlist': _playlist(playlist, request)})

    def patch(self, request, playlist_id):
        playlist = get_object_or_404(Playlist, id=playlist_id, owner__user=request.user)
        new_cover = image_input(request, 'cover')
        if new_cover and not isinstance(new_cover, str) and not (new_cover.content_type or '').startswith('image/'):
            return Response({'result': '歌单封面必须是图片文件'}, status=400)
        old_cover_name, old_cover_storage = file_snapshot(playlist.cover) if new_cover else (None, None)
        if 'name' in request.data: playlist.name = request.data.get('name', '').strip()[:80] or playlist.name
        if 'description' in request.data: playlist.description = request.data.get('description', '').strip()[:240]
        if 'is_public' in request.data: playlist.is_public = str(request.data.get('is_public')).lower() in ('1', 'true', 'yes')
        if new_cover: playlist.cover = new_cover
        playlist.updated_at = now(); playlist.save()
        if new_cover:
            delete_stored_file(old_cover_name, storage=old_cover_storage, model=Playlist, field_name='cover', instance=playlist)
        return Response({'result': 'success', 'playlist': _playlist(playlist, request)})

    def delete(self, request, playlist_id):
        playlist = get_object_or_404(Playlist, id=playlist_id, owner__user=request.user)
        cover_name, cover_storage = file_snapshot(playlist.cover)
        playlist.delete()
        delete_stored_file(cover_name, storage=cover_storage, model=Playlist, field_name='cover')
        return Response({'result': 'success'})


class PlaylistSongsView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, playlist_id):
        playlist = get_object_or_404(Playlist, id=playlist_id, owner__user=request.user)
        song = get_object_or_404(Song, id=request.data.get('song_id'))
        if PlaylistSong.objects.filter(playlist=playlist, song=song).exists():
            return Response({'result': '歌曲已在歌单中'}, status=409)
        position = (PlaylistSong.objects.filter(playlist=playlist).aggregate(last=Max('position'))['last'] or 0) + 1
        PlaylistSong.objects.create(playlist=playlist, song=song, position=position)
        playlist.updated_at = now(); playlist.save(update_fields=['updated_at'])
        return Response({'result': 'success', 'playlist': _playlist(playlist, request)})

    def delete(self, request, playlist_id, song_id):
        playlist = get_object_or_404(Playlist, id=playlist_id, owner__user=request.user)
        get_object_or_404(PlaylistSong, playlist=playlist, song_id=song_id).delete()
        return Response({'result': 'success'})


class ShareThrottle(AnonRateThrottle):
    rate = '60/min'


class SongShareView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ShareThrottle]

    def get(self, request, song_id):
        song = get_object_or_404(Song.objects.select_related('uploader__user'), pk=song_id)
        return Response({'result': 'success', 'song': _song(song)})

    def post(self, request, song_id):
        song = get_object_or_404(Song, pk=song_id)
        Song.objects.filter(pk=song.id).update(play_count=F('play_count') + 1)
        return Response({'result': 'success'})


class PlaylistOrderView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, playlist_id):
        playlist = get_object_or_404(Playlist, pk=playlist_id, owner__user=request.user)
        ids = request.data.get('song_ids')
        if not isinstance(ids, list) or len(ids) > 2000 or any(type(key) is not int for key in ids):
            return Response({'result': '请提交完整歌曲顺序'}, status=400)
        with transaction.atomic():
            Playlist.objects.select_for_update().get(pk=playlist.pk)
            rows = list(PlaylistSong.objects.filter(playlist=playlist))
            if len(set(ids)) != len(ids) or set(ids) != {row.song_id for row in rows}:
                return Response({'result': '歌单内容已改变，请刷新再调整顺序'}, status=409)
            positions = {key: index for index, key in enumerate(ids)}
            for row in rows:
                row.position = positions[row.song_id]
            PlaylistSong.objects.bulk_update(rows, ['position'])
            playlist.updated_at = now(); playlist.save(update_fields=['updated_at'])
        return Response({'result': 'success', 'playlist': _playlist(playlist, request)})


class PlaylistCopyView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, playlist_id):
        source = get_object_or_404(Playlist.objects.filter(Q(owner__user=request.user) | Q(is_public=True)), pk=playlist_id)
        profile = get_object_or_404(UserProfile, user=request.user)
        with transaction.atomic():
            target = Playlist.objects.create(owner=profile, name=f'{source.name[:72]} · 副本', description=source.description, is_public=False)
            PlaylistSong.objects.bulk_create([PlaylistSong(playlist=target, song_id=row.song_id, position=index) for index, row in enumerate(source.playlistsong_set.order_by('position','id'))])
        return Response({'result': 'success', 'playlist': _playlist(target, request)}, status=201)
