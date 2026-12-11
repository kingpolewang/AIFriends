from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.character import Character
from web.models.friend import Friend
from web.models.user import UserProfile
from web.views.utils.photo import safe_file_url


class GetOrCreateFriendView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        try:
            character_id = int(request.data.get('character_id'))
        except (TypeError, ValueError):
            raise ValidationError({'result': '角色参数无效'})
        character = get_object_or_404(Character.objects.select_related('author__user'), pk=character_id)
        user_profile, _ = UserProfile.objects.get_or_create(user=request.user)
        friend, _ = Friend.objects.get_or_create(character=character, me=user_profile)
        author = character.author
        return Response({
            'result': 'success',
            'friend': {
                'id': friend.id,
                'character': {
                    'name': character.name,
                    'profile': character.profile,
                    'photo': safe_file_url(character.photo),
                    'background_image': safe_file_url(character.background_image),
                    'author': {
                        'user_id': author.user_id,
                        'username': author.user.username,
                        'photo': safe_file_url(author.photo),
                    },
                },
            },
        })
