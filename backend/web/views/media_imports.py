import uuid
from urllib.parse import urlsplit

from django.db import IntegrityError, transaction
from django.db.models import Case, IntegerField, Value, When
from django.conf import settings
from django.shortcuts import get_object_or_404
from django.utils.timezone import now
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from web.models.media_import import MediaImportJob
from web.models.user import UserProfile
from web.services.remote_media import RemoteMediaError, public_target
from web.services.remote_media import image_from_bytes
from web.services.import_inputs import COVER_MAX_BYTES, discard_inputs, request_cookies, store_inputs

ACTIVE_IMPORTS = ('queued', 'analyzing', 'downloading', 'converting')


def job_data(job):
    return {'id': str(job.id), 'title': job.title, 'artist': job.artist, 'site': urlsplit(job.source_url).hostname,
            'url': job.source_url, 'cover_url': job.cover_url, 'album': job.album, 'genre': job.genre,
            'status': job.status, 'progress': job.progress, 'message': job.message,
            'downloaded_bytes': job.downloaded_bytes, 'total_bytes': job.total_bytes, 'eta_seconds': job.eta_seconds,
            'cancel_requested': job.cancel_requested, 'song_id': job.song_id, 'created_at': job.created_at.isoformat(),
            'cookie_supplied': job.cookie_supplied, 'cover_uploaded': job.cover_uploaded,
            'cover_as_url': job.cover_as_url, 'error_code': job.error_code, 'extractor_version': job.extractor_version}


class ImportThrottle(UserRateThrottle):
    rate = '12/hour'


@method_decorator(sensitive_post_parameters('cookie_text', 'cookie_file'), name='dispatch')
class MediaImportListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        # Keep a long-running task visible even after many newer failed/cancelled
        # requests, so it can still be monitored and cancelled from the page.
        jobs = MediaImportJob.objects.filter(owner__user=request.user).order_by(
            Case(When(status__in=ACTIVE_IMPORTS, then=Value(0)), default=Value(1), output_field=IntegerField()), '-created_at')[:20]
        return Response({'result': 'success', 'jobs': [job_data(job) for job in jobs], 'limits': {
            'max_bytes': getattr(settings, 'MEDIA_IMPORT_MAX_BYTES', 100 * 1024 * 1024),
            'max_duration': getattr(settings, 'MEDIA_IMPORT_MAX_DURATION', 3600)}})

    @sensitive_variables()
    def post(self, request):
        if not ImportThrottle().allow_request(request, self):
            return Response({'result': '创建任务较频繁，请稍后重试'}, status=429)
        try:
            key = uuid.UUID(str(request.data['request_id'])) if request.data.get('request_id') else uuid.uuid4()
            source = public_target(request.data.get('url'), resolve=False)[0]
            cover = public_target(request.data['cover_url'], resolve=False)[0] if request.data.get('cover_url') else ''
        except (ValueError, TypeError, RemoteMediaError):
            return Response({'result': '请输入有效的公网 HTTP/HTTPS 视频链接及图片链接'}, status=400)
        existing = MediaImportJob.objects.filter(pk=key).first()
        if existing:
            if existing.owner.user_id == request.user.id and existing.source_url == source:
                return Response({'result': 'success', 'job': job_data(existing)})
            return Response({'result': '请求标识已被使用，请重新创建任务'}, status=409)
        profile = get_object_or_404(UserProfile, user=request.user)
        try:
            cookies = request_cookies(request, source)
            cover_upload = request.FILES.get('cover')
            if cover_upload and cover:
                raise RemoteMediaError('本地封面和封面 URL 请选择一种提交')
            if cover_upload and cover_upload.size > COVER_MAX_BYTES:
                raise RemoteMediaError('封面不能超过 8MB')
            cover_upload = image_from_bytes(cover_upload.read(COVER_MAX_BYTES + 1)) if cover_upload else None
        except RemoteMediaError as error:
            return Response({'result': str(error)}, status=400)
        created = False
        try:
            with transaction.atomic():
                UserProfile.objects.select_for_update().get(pk=profile.pk)
                # Recheck after obtaining the owner lock: a retried POST may have
                # completed while this request was waiting for the lock.
                existing = MediaImportJob.objects.filter(pk=key).first()
                if existing:
                    if existing.owner_id == profile.id and existing.source_url == source:
                        return Response({'result': 'success', 'job': job_data(existing)})
                    return Response({'result': '请求标识已被使用，请重新创建任务'}, status=409)
                if MediaImportJob.objects.filter(owner=profile, status__in=ACTIVE_IMPORTS).count() >= 2:
                    return Response({'result': '你已有两个处理中任务，请等待完成或取消后再试'}, status=409)
                job = MediaImportJob.objects.create(id=key, owner=profile, source_url=source, cover_url=cover,
                    cover_as_url=str(request.data.get('cover_as_url', '')).lower() in ('true','1','yes'),
                    cookie_supplied=cookies is not None, cover_uploaded=cover_upload is not None,
                    **{field: str(request.data.get(field) or '').strip()[:limit] for field, limit in [('title', 120), ('artist', 120), ('album', 120), ('genre', 40)]})
                created = True
                store_inputs(job, cookies=cookies, cover=cover_upload)
        except IntegrityError:
            if created:
                discard_inputs(key)
            existing = MediaImportJob.objects.filter(pk=key, owner=profile, source_url=source).first()
            if existing:
                return Response({'result': 'success', 'job': job_data(existing)})
            return Response({'result': '请求标识已被使用，请重新创建任务'}, status=409)
        except (RemoteMediaError, OSError) as error:
            if created:
                discard_inputs(key)
            return Response({'result': str(error) if isinstance(error, RemoteMediaError) else '临时输入保存失败，请稍后重试或联系管理员检查私有目录权限'}, status=400 if isinstance(error, RemoteMediaError) else 503)
        return Response({'result': 'success', 'job': job_data(job)}, status=202)

    def delete(self, request):
        rows = MediaImportJob.objects.filter(owner__user=request.user).exclude(status__in=ACTIVE_IMPORTS)
        count, _ = rows.delete()
        return Response({'result': 'success', 'deleted_count': count})


class MediaImportDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def owned_job(self, request, job_id):
        return get_object_or_404(MediaImportJob, id=job_id, owner__user=request.user)

    def get(self, request, job_id):
        return Response({'result': 'success', 'job': job_data(self.owned_job(request, job_id))})

    def delete(self, request, job_id):
        with transaction.atomic():
            job = get_object_or_404(MediaImportJob.objects.select_for_update(), id=job_id, owner__user=request.user)
            if job.status not in ACTIVE_IMPORTS:
                job.delete()
                return Response({'result': 'success', 'deleted_id': str(job_id)})
            MediaImportJob.objects.filter(pk=job.pk, status__in=ACTIVE_IMPORTS).update(status='cancelled', cancel_requested=True,
                message='已取消任务', finished_at=now(), updated_at=now())
            transaction.on_commit(lambda: discard_inputs(job_id))
            job.refresh_from_db()
        return Response({'result': 'success', 'job': job_data(job)})
