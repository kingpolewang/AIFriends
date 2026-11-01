from rest_framework.response import Response
from rest_framework.views import APIView
from django.db.models.functions import Substr

from web.models.character import Character
from web.services.search import pagination, search_query, search_rows


class HomePageIndexView(APIView):
    def get(self, request):
        try:
            offset, size = pagination(request.query_params)
            # Keep the old parameter working for already-open clients.
            query = search_query(request.query_params.get('q', request.query_params.get('search_query', '')))
        except ValueError as error:
            return Response({'result': str(error)}, status=400)
        rows = search_rows(Character.objects.select_related('author__user'), query,
            {'name': 30, 'profile': 1, 'author__user__username': 4}, primary='name')
        rows = list(rows.annotate(search_profile=Substr('profile', 1, 240)).defer('profile')
                    .order_by(*(['-search_rank', '-id'] if query else ['-id']))[offset:offset+size+1])
        characters = []
        for character in rows[:size]:
            author = character.author
            characters.append({
                'id': character.id, 'name': character.name, 'profile': character.search_profile,
                'photo': character.photo.url if character.photo else '',
                'background_image': character.background_image.url if character.background_image else '',
                'author': {'user_id': author.user_id, 'username': author.user.username,
                           'photo': author.photo.url if author.photo else ''},
            })
        return Response({'result': 'success', 'characters': characters, 'has_more': len(rows) > size, 'query': query})
