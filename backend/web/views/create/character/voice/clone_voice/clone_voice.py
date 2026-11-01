import logging
import re
from pathlib import Path

from django.views.decorators.debug import sensitive_variables
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.character import Voice
from web.views.create.character.voice.custom.create_voice import VoiceServiceError, create_voice
from web.services.voice_audio import MAX_AUDIO_SIZE, SAMPLE_SECONDS, VoiceAudioError, prepared_voice_audio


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

        voice_name = _clean_voice_name(request.data.get('name'))
        try:
            sample_start = request.data.get('sample_start', 0)
            with prepared_voice_audio(audio, sample_start=sample_start) as (sample, duration):
                result = create_voice(sample, prefix=voice_name)
            output = result.get('output') if isinstance(result.get('output'), dict) else {}
            voice_id = output.get('voice_id') or output.get('voiceId') or result.get('voice_id')
            if not voice_id:
                return Response({'result': '语音服务未返回音色编号，请稍后重试'}, status=status.HTTP_502_BAD_GATEWAY)
            voice_obj = Voice.objects.create(name=voice_name, voice_id=str(voice_id))
            return Response({
                'result': 'success',
                'voice': {'id': voice_obj.id, 'name': voice_obj.name}, 'audio_duration': round(duration, 2),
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
