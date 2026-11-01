import math
import uuid
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.db.models import Q, F, Count
from django.shortcuts import get_object_or_404
from django.utils.timezone import now
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.exceptions import ValidationError
from web.models.cinema import Movie, MoviePreference, CinemaRoom, CinemaMember, CinemaMessage
from web.models.user import UserProfile
from web.services.image_inputs import image_input
from web.services.remote_media import public_target, RemoteMediaError
from web.services.cinema_sources import is_playback_page, resolve_playback_page
from web.views.utils.photo import delete_stored_file


def source_type(value):
    value = str(value or 'auto').strip().lower()
    if value not in ('auto','page','native','hls','dash','flv','mpegts'):
        raise ValidationError({'result': '视频链接类型无效'})
    return value


def visible_movies(user):
    return Movie.objects.filter(Q(is_public=True) | Q(owner__user=user))


def validate_video(video):
    if video:
        ext = video.name.rsplit('.', 1)[-1].lower()
        if ext not in ('mp4', 'webm', 'm4v', 'ogv') or video.size > getattr(settings, 'CINEMA_MAX_UPLOAD_BYTES', 1024**3):
            raise ValidationError({'result': '视频须为 MP4、WEBM、M4V、OGV，并符合上传大小限制'})


def movie_data(movie, request, *, summary=False):
    data = {'id': movie.id, 'title': movie.title, 'description': movie.description, 'category': movie.category,
            'source_type': movie.source_type, 'source': movie.video.url if movie.video else movie.source_url,
            'cover': movie.cover.url if movie.cover else '', 'duration': movie.duration,
            'is_public': movie.is_public, 'play_count': movie.play_count, 'owner_id': movie.owner.user_id,
            'owner_name': movie.owner.user.username, 'can_edit': movie.owner.user_id == request.user.id,
            'created_at': movie.created_at.isoformat()}
    if summary:
        data.pop('description'); data.pop('source')
    return data


def bounded_number(value, upper, *, lower=0):
    try:
        if type(value) is bool:
            raise ValueError()
        result = float(value)
        if not math.isfinite(result) or not lower <= result <= upper:
            raise ValueError()
        return result
    except (TypeError, ValueError):
        raise ValidationError({'result': '播放参数无效'}) from None


class MovieListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from web.services.search import search_query, search_rows, pagination
        try:
            query = search_query(request.query_params.get('q'))
            offset, size = pagination(request.query_params, default=24)
        except ValueError as error:
            return Response({'result': str(error)}, status=400)
        rows = search_rows(visible_movies(request.user).select_related('owner__user'), query,
                           {'title': 20, 'description': 2, 'category': 5}, primary='title')
        category = request.query_params.get('category', '')
        if category:
            rows = rows.filter(category=category)
        scope = request.query_params.get('scope')
        if scope == 'mine':
            rows = rows.filter(owner__user=request.user)
        if scope in ('favorite', 'history'):
            prefs = MoviePreference.objects.filter(user__user=request.user)
            if scope == 'favorite':
                prefs = prefs.filter(favorite=True)
            rows = rows.filter(id__in=prefs.values('movie_id'))
        order = '-play_count' if request.query_params.get('sort') == 'popular' else '-created_at'
        found = list(rows.order_by(order, '-id')[offset:offset + size + 1])
        return Response({'result': 'success', 'movies': [movie_data(row, request, summary=True) for row in found[:size]], 'has_more': len(found) > size,
                         'max_upload_bytes': getattr(settings, 'CINEMA_MAX_UPLOAD_BYTES', 1024 * 1024 * 1024)})

    def post(self, request):
        title = str(request.data.get('title') or '').strip()
        video = request.FILES.get('video')
        source = str(request.data.get('source_url') or '').strip()
        if not title or len(title) > 160 or bool(video) == bool(source):
            return Response({'result': '填写标题，并选择本地视频或视频直链其中一种'}, status=400)
        validate_video(video)
        selected_type = source_type(request.data.get('source_type'))
        if source:
            try:
                source = public_target(source, resolve=False)[0]
            except RemoteMediaError:
                return Response({'result': '请输入有效的视频直链，支持 HTTP/HTTPS'}, status=400)
        profile = UserProfile.objects.get_or_create(user=request.user)[0]
        row = Movie.objects.create(owner=profile, title=title, video=video, source_url=source, source_type='native' if video else selected_type,
            description=str(request.data.get('description') or '')[:10000], category=str(request.data.get('category') or '其他')[:40],
            cover=image_input(request, 'cover'), is_public=str(request.data.get('is_public', 'true')).lower() in ('true','1','yes'))
        return Response({'result': 'success', 'movie': movie_data(row, request)}, status=201)


class MovieDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, movie_id):
        movie = get_object_or_404(visible_movies(request.user).select_related('owner__user'), pk=movie_id)
        pref = MoviePreference.objects.filter(user__user=request.user, movie=movie).first()
        return Response({'result': 'success', 'movie': movie_data(movie, request),
                         'preference': {'position': pref.position if pref else 0, 'favorite': pref.favorite if pref else False}})

    def patch(self, request, movie_id):
        movie = get_object_or_404(Movie, pk=movie_id, owner__user=request.user)
        title = str(request.data.get('title', movie.title)).strip()
        if not title or len(title) > 160:
            return Response({'result': '视频标题须为1至160个字符'}, status=400)
        old_cover = movie.cover.name
        cover = image_input(request, 'cover')
        video = request.FILES.get('video')
        source = str(request.data.get('source_url') or '').strip()
        if video and source:
            return Response({'result': '替换视频时，请选择文件或直链其中一种'}, status=400)
        validate_video(video)
        if source:
            try:
                source = public_target(source, resolve=False)[0]
            except RemoteMediaError:
                return Response({'result': '视频直链无效'}, status=400)
        if video or source:
            movie.video = video or ''
            movie.source_url = source
            movie.duration = 0
        movie.source_type = 'native' if movie.video else source_type(request.data.get('source_type',movie.source_type))
        movie.title = title
        for field, limit in [('description',10000),('category',40)]:
            if field in request.data:
                setattr(movie, field, str(request.data[field])[:limit])
        if 'is_public' in request.data:
            movie.is_public = str(request.data['is_public']).lower() in ('true','1','yes')
        if cover:
            movie.cover = cover
        movie.save()
        if cover:
            delete_stored_file(old_cover, model=Movie, field_name='cover')
        return Response({'result': 'success', 'movie': movie_data(movie, request)})

    def delete(self, request, movie_id):
        movie = get_object_or_404(Movie, pk=movie_id, owner__user=request.user)
        audio, cover = movie.video.name, movie.cover.name
        rooms = list(CinemaRoom.objects.filter(movie=movie).values_list('id', flat=True))
        movie.delete()
        CinemaRoom.objects.filter(pk__in=rooms).update(is_playing=False, position=0, revision=F('revision')+1)
        delete_stored_file(audio, model=Movie, field_name='video')
        delete_stored_file(cover, model=Movie, field_name='cover')
        return Response({'result': 'success'})


class MoviePlaybackView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, movie_id):
        movie = get_object_or_404(visible_movies(request.user), pk=movie_id)
        if movie.video or not is_playback_page(movie.source_url, movie.source_type):
            return Response({'result': 'success', 'playback': {
                'source': movie.video.url if movie.video else movie.source_url,
                'source_type': movie.source_type, 'page_url': '',
            }})
        try:
            playback = resolve_playback_page(movie.source_url)
        except RemoteMediaError as error:
            return Response({'result': str(error)}, status=422)
        return Response({'result': 'success', 'playback': playback})


class MovieResolveView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            playback = resolve_playback_page(str(request.data.get('url') or '').strip())
        except RemoteMediaError as error:
            return Response({'result': str(error)}, status=422)
        return Response({'result': 'success', 'playback': playback})


class MoviePreferenceView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, movie_id):
        movie = get_object_or_404(visible_movies(request.user), pk=movie_id)
        position = bounded_number(request.data.get('position', 0), movie.duration or 86400)
        profile = UserProfile.objects.get_or_create(user=request.user)[0]
        pref, _ = MoviePreference.objects.get_or_create(user=profile, movie=movie)
        pref.position = position
        if 'favorite' in request.data:
            if type(request.data['favorite']) is not bool:
                return Response({'result': '收藏参数须为布尔值'}, status=400)
            pref.favorite = request.data['favorite']
        pref.updated_at = now(); pref.save()
        if request.data.get('played') is True:
            Movie.objects.filter(pk=movie.pk).update(play_count=F('play_count')+1)
        if not movie.duration and request.data.get('duration'):
            length = bounded_number(request.data['duration'], 86400, lower=1)
            Movie.objects.filter(pk=movie.pk, duration=0).update(duration=int(length))
        return Response({'result': 'success', 'favorite': pref.favorite})


def room_position(room, at=None):
    value = room.position
    if room.is_playing:
        value += max(0, ((at or now()) - room.position_updated_at).total_seconds()) * room.playback_rate
    if room.movie and room.movie.duration:
        value = min(value, room.movie.duration)
    return max(0, value)


def room_data(room, request, *, full=True):
    position = room_position(room)
    visible_movie = room.movie if room.movie_id and room.movie.is_public else None
    playing = bool(room.is_playing and visible_movie and (not room.movie.duration or position < room.movie.duration))
    data = {'id': room.id, 'name': room.name, 'owner_id': room.owner.user_id,
            'owner_name': room.owner.user.username, 'allow_control': room.allow_control,
            'can_control': room.owner.user_id == request.user.id or room.allow_control,
            'revision': room.revision, 'position': position, 'is_playing': playing, 'playback_rate': room.playback_rate,
            'movie_id': visible_movie.id if visible_movie else None,
            'server_time': now().isoformat()}
    if full or not visible_movie:
        data['movie'] = movie_data(visible_movie, request) if visible_movie else None
    return data


def get_room(room_id):
    return get_object_or_404(CinemaRoom.objects.select_related('owner__user','movie__owner__user'), pk=room_id)


def member(request, room):
    row = get_object_or_404(CinemaMember, room=room, user__user=request.user)
    if row.last_seen_at < now() - timedelta(seconds=10):
        CinemaMember.objects.filter(pk=row.pk).update(last_seen_at=now())
    return row


class CinemaRoomListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        rooms = CinemaRoom.objects.select_related('owner__user','movie').annotate(online=Count('members', filter=Q(members__last_seen_at__gte=now()-timedelta(seconds=45)))).order_by('-updated_at')[:50]
        return Response({'result': 'success', 'rooms': [{'id':r.id,'name':r.name,'owner_id':r.owner.user_id,'owner_name':r.owner.user.username,'movie_title':r.movie.title if r.movie_id and r.movie.is_public else '', 'online_count':r.online} for r in rooms]})

    def post(self, request):
        name = str(request.data.get('name') or '').strip()
        if not name or len(name) > 100:
            return Response({'result': '房间名须为1至100个字符'}, status=400)
        movie = get_object_or_404(visible_movies(request.user), pk=request.data['movie_id']) if request.data.get('movie_id') else None
        if movie and not movie.is_public:
            return Response({'result': '共同观影请先将视频设置为公开'}, status=400)
        with transaction.atomic():
            room = CinemaRoom.objects.create(owner=UserProfile.objects.get_or_create(user=request.user)[0], name=name, movie=movie)
            CinemaMember.objects.create(room=room, user=room.owner)
        return Response({'result': 'success', 'state': room_data(room, request)}, status=201)


class CinemaRoomDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, room_id):
        room = get_room(room_id); member(request, room)
        try:
            after = max(0, int(request.query_params.get('after_id', 0)))
        except ValueError:
            return Response({'result': '消息游标无效'}, status=400)
        rows = room.messages.select_related('user__user')
        rows = list(rows.filter(id__gt=after).order_by('id')[:50]) if after else list(reversed(list(rows.order_by('-id')[:50])))
        online = room.members.filter(last_seen_at__gte=now()-timedelta(seconds=45)).select_related('user__user')[:50]
        full = str(request.query_params.get('since','')) != str(room.revision)
        return Response({'result': 'success', 'state': room_data(room, request, full=full),
                         'messages': [{'id':r.id,'text':r.text,'username':r.user.user.username if r.user else '已注销用户','user_id':r.user.user_id if r.user else None,'created_at':r.created_at.isoformat()} for r in rows],
                         'members':[{'id':r.user.user_id,'username':r.user.user.username} for r in online]})

    def delete(self, request, room_id):
        room = get_room(room_id)
        if room.owner.user_id != request.user.id and not request.user.is_staff:
            return Response({'result': '仅房主可删除房间'}, status=403)
        room.delete()
        return Response({'result': 'success'})


class CinemaRoomJoinView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, room_id):
        room = get_room(room_id)
        profile = UserProfile.objects.get_or_create(user=request.user)[0]
        CinemaMember.objects.update_or_create(room=room, user=profile, defaults={'last_seen_at':now()})
        return Response({'result':'success','state':room_data(room,request)})

    def delete(self, request, room_id):
        CinemaMember.objects.filter(room_id=room_id,user__user=request.user).delete()
        return Response({'result':'success'})


class CinemaRoomControlView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, room_id):
        room = get_room(room_id); member(request, room)
        if not room.allow_control and room.owner.user_id != request.user.id:
            return Response({'result':'房主未开启共同控制'},status=403)
        revision = request.data.get('revision')
        with transaction.atomic():
            if type(revision) is not int or not CinemaRoom.objects.filter(pk=room.pk,revision=revision).update(revision=F('revision')):
                return Response({'result':'播放状态已更新，请重试','state':room_data(get_room(room_id),request)},status=409)
            room = get_room(room_id)
            room.position = room_position(room)
            action = request.data.get('action')
            if action == 'movie':
                movie = get_object_or_404(Movie, pk=request.data.get('movie_id'), is_public=True)
                room.movie = movie; room.position=0; room.is_playing=False
            elif action in ('play','pause'):
                if action == 'play' and not room.movie_id:
                    return Response({'result':'请先选择视频'},status=400)
                if action == 'play' and room.movie.duration and room.position >= room.movie.duration:
                    room.position=0
                room.is_playing = action == 'play'
            elif action == 'seek':
                room.position = bounded_number(request.data.get('position'), room.movie.duration if room.movie_id and room.movie.duration else 86400)
            elif action == 'rate':
                rate = bounded_number(request.data.get('rate'), 2, lower=.5)
                room.playback_rate = rate
            elif action == 'permissions':
                if room.owner.user_id != request.user.id or type(request.data.get('allow_control')) is not bool:
                    return Response({'result':'仅房主可修改控制权限'},status=403)
                room.allow_control=request.data['allow_control']
            else:
                return Response({'result':'不支持的观影操作'},status=400)
            room.position_updated_at=now(); room.updated_at=now(); room.revision += 1; room.save()
        return Response({'result':'success','state':room_data(room,request)})


class CinemaMessagesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, room_id):
        room = get_room(room_id); member(request, room)
        try:
            before = max(0, int(request.query_params.get('before_id', 0)))
        except (ValueError, TypeError):
            return Response({'result': '消息游标无效'}, status=400)
        rows = room.messages.select_related('user__user')
        if before:
            rows = rows.filter(id__lt=before)
        rows = list(rows.order_by('-id')[:51])
        return Response({'result': 'success', 'has_more': len(rows) > 50,
                         'messages': [{'id':r.id,'text':r.text,'username':r.user.user.username if r.user else '已注销用户',
                                       'user_id':r.user.user_id if r.user else None,'created_at':r.created_at.isoformat()}
                                      for r in reversed(rows[:50])]})

    def post(self, request, room_id):
        room = get_room(room_id); row = member(request, room)
        text = str(request.data.get('text') or '').strip()
        try:
            key=uuid.UUID(str(request.data.get('request_id')))
        except (ValueError, TypeError):
            return Response({'result':'消息编号无效'},status=400)
        if not text or len(text)>1000:
            return Response({'result':'消息须为1至1000个字符'},status=400)
        existing = room.messages.filter(request_id=key).first()
        if existing and existing.user_id != row.user_id:
            return Response({'result':'消息编号冲突'},status=409)
        if not existing and room.messages.filter(user=row.user,created_at__gte=now()-timedelta(seconds=1)).exists():
            return Response({'result':'发送太快，请稍候'},status=429)
        saved, _ = CinemaMessage.objects.get_or_create(room=room,request_id=key,defaults={'user':row.user,'text':text})
        if saved.user_id != row.user_id:
            return Response({'result':'消息编号冲突'},status=409)
        return Response({'result':'success','message':{'id':saved.id,'text':saved.text,'username':request.user.username,
                         'user_id':request.user.id,'created_at':saved.created_at.isoformat()}})
