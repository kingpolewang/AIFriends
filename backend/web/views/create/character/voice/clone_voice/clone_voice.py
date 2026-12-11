import logging
import re
from pathlib import Path

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.timezone import now
from django.views.decorators.debug import sensitive_variables
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.character import Character, Voice
from web.views.create.character.voice.custom.create_voice import VoiceServiceError, create_voice
from web.services.voice_audio import (
    MAX_AUDIO_SIZE, SAMPLE_SECONDS, VoiceAudioError, normalize_realtime_voice_sample, prepared_voice_audio,
)
from web.services.voice_enrollment import realtime_model, voice_catalog_item


logger = logging.getLogger(__name__)
ALLOWED_AUDIO_EXTENSIONS = {'mp3', 'wav', 'ogg', 'oga', 'm4a', 'aac', 'flac', 'webm', 'mp4'}
ALLOWED_AUDIO_TYPES = {
    'audio/mpeg', 'audio/mp3', 'audio/wav', 'audio/x-wav', 'audio/wave',
    'audio/ogg', 'audio/mp4', 'audio/x-m4a', 'audio/aac', 'audio/flac',
    'audio/webm', 'video/webm', 'application/ogg',
}


def _clean_voice_name(value):
    name = re.sub(r'[^\w\u4e00-\u9fff -]', '', str(value or '')).strip()
    return name[:40] or '我的音色'


class CloneVoiceView(APIView):
    permission_classes = (IsAuthenticated,)
    parser_classes = (MultiPartParser, FormParser)

    @sensitive_variables()
    def post(self, request):
        audio = request.FILES.get('audio')
        if not audio:
            return Response({'result': '请先上传或录制一段声音'}, status=status.HTTP_400_BAD_REQUEST)
        if audio.size > MAX_AUDIO_SIZE:
            return Response({'result': '声音文件不能超过100MB'}, status=status.HTTP_400_BAD_REQUEST)

        extension = Path(audio.name or '').suffix.lower().lstrip('.')
        content_type = (audio.content_type or '').lower()
        if extension not in ALLOWED_AUDIO_EXTENSIONS and content_type not in ALLOWED_AUDIO_TYPES:
            return Response({'result': '仅支持 MP3、WAV、M4A、OGG、AAC、FLAC 或 WEBM 音频'}, status=status.HTTP_400_BAD_REQUEST)

        sync_character = None
        selected_voice = None
        if 'sync_character_id' in request.data:
            try:
                character_id = int(request.data['sync_character_id'])
                voice_id = int(request.data.get('sync_voice_id'))
                if not 1 <= character_id <= 2**63 - 1 or not 1 <= voice_id <= 2**63 - 1:
                    raise ValueError
                raw_expected = request.data.get('sync_expected_voice_id', voice_id)
                expected_voice_id = None if raw_expected in (None, '') else int(raw_expected)
                if expected_voice_id is not None and not 1 <= expected_voice_id <= 2**63 - 1:
                    raise ValueError
            except (TypeError, ValueError):
                return Response({'result': '角色或音色编号无效'}, status=400)
            sync_character = get_object_or_404(Character, pk=character_id, author__user=request.user)
            if sync_character.voice_id != expected_voice_id:
                return Response({'result': '角色音色已变更，请刷新编辑页'}, status=409)
            selected_voice = Voice.objects.filter(pk=voice_id).first()
            if selected_voice is None:
                return Response({'result': '所选音色已删除，请刷新音色列表'}, status=404)

        voice_name = selected_voice.name if selected_voice else _clean_voice_name(request.data.get('name'))
        create_realtime_voice = bool(sync_character) or request.data.get('realtime_clone', True) in (True, 'true', '1', 'on')
        model = realtime_model()
        realtime_error = ''
        realtime_voice_id = ''
        try:
            sample_start = request.data.get('sample_start', 0)
            with prepared_voice_audio(audio, sample_start=sample_start) as (sample, duration):
                if selected_voice:
                    ordinary_voice_id = selected_voice.voice_id
                else:
                    result = create_voice(sample, prefix=voice_name)
                    output = result.get('output') or {}
                    ordinary_voice_id = output.get('voice_id') or output.get('voiceId') or result.get('voice_id')
                    if not ordinary_voice_id:
                        return Response({'result': '语音服务未返回音色编号，请稍后重试'}, status=502)
                if create_realtime_voice:
                    try:
                        result = create_voice(normalize_realtime_voice_sample(sample), prefix=voice_name, target_model=model)
                        realtime_voice_id = result['output']['voice'].strip()
                    except (VoiceServiceError, VoiceAudioError) as exc:
                        if sync_character:
                            raise
                        realtime_error = str(exc)
                        logger.warning('Optional realtime voice clone failed user_id=%s code=%s', request.user.id, exc.code)

            with transaction.atomic():
                voice_obj = Voice.objects.create(name=voice_name, voice_id=ordinary_voice_id,
                    realtime_voice_id=realtime_voice_id, realtime_voice_model=model if realtime_voice_id else '')
                if sync_character:
                    # Audio profiles can be shared by several users. Rebind only this role.
                    updated = Character.objects.filter(pk=sync_character.pk, voice_id=expected_voice_id,
                        author__user=request.user).update(voice=voice_obj, update_time=now())
                    if not updated:
                        transaction.set_rollback(True)
                        return Response({'result': '角色音色已变更，请刷新编辑页'}, status=409)
            return Response({
                'result': 'success',
                'voice': voice_catalog_item(voice_obj, model),
                'character_synced': bool(sync_character),
                'realtime_clone_error': realtime_error,
                'audio_duration': round(duration, 2),
                'sample_start': round(float(sample_start), 2), 'sample_duration': round(min(SAMPLE_SECONDS, duration-float(sample_start)), 2),
            })
        except VoiceAudioError as exc:
            return Response({'result': str(exc), 'code': exc.code}, status=exc.status)
        except VoiceServiceError as exc:
            return Response({'result': str(exc), 'code': exc.code, 'request_id': exc.request_id,
                             'upstream_status': exc.upstream_status}, status=status.HTTP_502_BAD_GATEWAY)
        except Exception:
            logger.error('Voice clone failed unexpectedly user_id=%s', request.user.id)
            return Response({'result': '音色生成失败，请稍后重试'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
