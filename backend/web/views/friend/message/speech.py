import logging

from asgiref.sync import async_to_sync
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from web.models.friend import Message
from web.services.friend_speech import FriendSpeechError, synthesize_friend_reply

logger = logging.getLogger(__name__)


class FriendSpeechThrottle(UserRateThrottle):
    scope = 'friend_speech'
    rate = '20/min'


class FriendSpeechView(APIView):
    permission_classes = (IsAuthenticated,)
    throttle_classes = (FriendSpeechThrottle,)

    def post(self, request, message_id):
        message = get_object_or_404(
            Message.objects.select_related('friend__character__voice'),
            pk=message_id, friend__me__user=request.user,
        )
        text = message.output.strip()[:20000]
        voice = message.friend.character.voice
        if not text:
            return Response({'result': '这条回复没有可朗读的内容'}, status=400)
        if not voice or not voice.voice_id:
            return Response({'result': '当前好友没有设置可用的朗读音色'}, status=409)

        try:
            audio = async_to_sync(synthesize_friend_reply)(text, voice.voice_id)
        except TimeoutError:
            return Response({'result': '语音合成超时，请稍后重试'}, status=504)
        except FriendSpeechError as error:
            return Response({'result': str(error)}, status=502)
        except Exception:
            logger.exception('Friend reply speech failed message=%s', message_id)
            return Response({'result': '暂时无法合成语音，请稍后重试'}, status=502)
        response = HttpResponse(audio, content_type='audio/mpeg')
        response['Cache-Control'] = 'private, no-store'
        return response
