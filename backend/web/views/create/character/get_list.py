from django.contrib.auth.models import User
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.character import Character
from web.models.user import UserProfile
from web.views.utils.photo import safe_file_url


class GetListCharacterView(APIView):
    def get(self, request):
        try:
            offset = int(request.query_params.get('item_count', 0))
            user_id = int(request.query_params.get('user_id'))
        except (TypeError, ValueError):
            raise ValidationError({'result': '用户或分页参数无效'})
        if offset < 0 or offset > 100000:
            raise ValidationError({'result': '分页参数超出范围'})

        user = get_object_or_404(User, pk=user_id)
        user_profile, _ = UserProfile.objects.get_or_create(user=user)
        characters = Character.objects.filter(author=user_profile).select_related(
            'author__user', 'author'
        ).order_by('-id')[offset:offset + 20]

        characters_list = [{
            'id': character.id,
            'name': character.name,
            'profile': character.profile,
            'photo': safe_file_url(character.photo),
            'background_image': safe_file_url(character.background_image),
            'author': {
                'user_id': character.author.user_id,
                'username': character.author.user.username,
                'photo': safe_file_url(character.author.photo),
            },
        } for character in characters]

        return Response({
            'result': 'success',
            'user_profile': {
                'user_id': user.id,
                'username': user.username,
                'profile': user_profile.profile,
                'photo': safe_file_url(user_profile.photo),
            },
            'characters': characters_list,
        })
