from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.character import Character, Voice
from web.services.voice_enrollment import realtime_model, voice_catalog_item
from web.views.utils.photo import safe_file_url


class GetSingleCharacterView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        character = get_object_or_404(
            Character.objects.select_related('voice'),
            id=request.query_params.get('character_id'),
            author__user=request.user,
        )
        model = realtime_model()
        voices = [voice_catalog_item(voice, model) for voice in Voice.objects.order_by('-id')]
        return Response({
            'result': 'success',
            'character': {
                'id': character.id,
                'name': character.name,
                'profile': character.profile,
                'photo': safe_file_url(character.photo),
                'background_image': safe_file_url(character.background_image),
                # Use the raw FK value; characters whose shared voice was removed
                # remain editable and can be assigned a replacement voice.
                'voice_id': character.voice_id,
            },
            'voices': voices,
        })
