import os
import re
import uuid
from pathlib import Path

from django.conf import settings
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.character import Voice
from web.views.create.character.voice.custom.create_voice import VoiceServiceError, create_voice


MAX_AUDIO_SIZE = 20 * 1024 * 1024
ALLOWED_AUDIO_EXTENSIONS = {'mp3', 'wav', 'ogg', 'oga', 'm4a', 'aac', 'flac', 'webm', 'mp4'}
ALLOWED_AUDIO_TYPES = {
    'audio/mpeg', 'audio/mp3', 'audio/wav', 'audio/x-wav', 'audio/wave',
    'audio/ogg', 'audio/mp4', 'audio/x-m4a', 'audio/aac', 'audio/flac',
    'audio/webm', 'video/webm', 'application/ogg',
}


def _clean_voice_name(value):
    name = re.sub(r'[^\w\u4e00-\u9fff -]', '', str(value or '')).strip()
    return name[:40] or '我的音色'


def _public_media_url(request, file_name):
    media_base = (os.getenv('MEDIA_PUBLIC_URL') or '').strip().rstrip('/')
    if media_base:
        return f'{media_base}/tmp/{file_name}'
    relative_url = f'{settings.MEDIA_URL.rstrip("/")}/tmp/{file_name}'
    return request.build_absolute_uri(relative_url)


class CloneVoiceView(APIView):
    permission_classes = (IsAuthenticated,)
    parser_classes = (MultiPartParser, FormParser)

    def post(self, request):
        audio = request.FILES.get('audio')
        if not audio:
            return Response({'result': '请先上传或录制一段声音'}, status=status.HTTP_400_BAD_REQUEST)
        if audio.size < 32 * 1024:
            return Response({'result': '声音文件太短或内容过少，请上传更清晰的录音'}, status=status.HTTP_400_BAD_REQUEST)
        if audio.size > MAX_AUDIO_SIZE:
            return Response({'result': '声音文件不能超过20MB'}, status=status.HTTP_400_BAD_REQUEST)

        extension = Path(audio.name or '').suffix.lower().lstrip('.')
        content_type = (audio.content_type or '').lower()
        if extension not in ALLOWED_AUDIO_EXTENSIONS and content_type not in ALLOWED_AUDIO_TYPES:
            return Response({'result': '仅支持 MP3、WAV、M4A、OGG、AAC、FLAC 或 WEBM 音频'}, status=status.HTTP_400_BAD_REQUEST)

        voice_name = _clean_voice_name(request.data.get('name'))
        temp_path = None
        try:
            extension_by_type = {
                'audio/mpeg': 'mp3', 'audio/mp3': 'mp3', 'audio/wav': 'wav',
                'audio/x-wav': 'wav', 'audio/wave': 'wav', 'audio/ogg': 'ogg',
                'application/ogg': 'ogg', 'audio/mp4': 'm4a', 'audio/x-m4a': 'm4a',
                'audio/aac': 'aac', 'audio/flac': 'flac', 'audio/webm': 'webm',
                'video/webm': 'webm',
            }
            actual_extension = extension if extension in ALLOWED_AUDIO_EXTENSIONS else extension_by_type.get(content_type, 'webm')
            file_name = f'{uuid.uuid4().hex}.{actual_extension}'
            temp_path = Path(settings.MEDIA_ROOT) / 'tmp' / file_name
            temp_path.parent.mkdir(parents=True, exist_ok=True)
            with temp_path.open('wb') as f:
                for chunk in audio.chunks():
                    f.write(chunk)

            voice_url = _public_media_url(request, file_name)
            result = create_voice(voice_url, prefix=voice_name)
            output = result.get('output') if isinstance(result.get('output'), dict) else {}
            voice_id = output.get('voice_id') or output.get('voiceId') or result.get('voice_id')
            if not voice_id:
                return Response({'result': '语音服务未返回音色编号，请稍后重试'}, status=status.HTTP_502_BAD_GATEWAY)
            voice_obj = Voice.objects.create(name=voice_name, voice_id=str(voice_id))
            return Response({
                'result': 'success',
                'voice': {'id': voice_obj.id, 'name': voice_obj.name},
            })
        except VoiceServiceError as exc:
            return Response({'result': str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
        except Exception:
            return Response({'result': '音色生成失败，请稍后重试'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        finally:
            if temp_path:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass
