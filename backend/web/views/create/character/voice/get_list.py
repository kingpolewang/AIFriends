from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.character import Voice
from web.services.voice_enrollment import realtime_model, voice_catalog_item


class GetVoiceListView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request):
        try:
            model = realtime_model()
            voices = [voice_catalog_item(voice, model) for voice in Voice.objects.order_by('-id')]
            return Response({
                'result': 'success',
                'voices': voices,
            })
        except:
            return Response({
                'result': '系统异常请稍后重试',
            })
