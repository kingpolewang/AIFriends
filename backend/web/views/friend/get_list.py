from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from django.db.models import OuterRef, Subquery
from django.db.models.functions import Substr
from web.models.friend import Friend, Message
from web.services.search import pagination, search_query, search_rows


class GetListFriendView(APIView):
    permission_classes = (IsAuthenticated,)
    def get(self, request):
        try:
            items_count, size = pagination(request.query_params)
            query = search_query(request.query_params.get('q'))
            rows = search_rows(Friend.objects.filter(me__user=request.user).select_related('character__author__user'),
                query, {'character__name': 30, 'character__profile': 1, 'character__author__user__username': 4}, primary='character__name')
            order = ['-search_rank', '-update_time', '-id'] if query else ['-update_time', '-id']
            latest = Message.objects.filter(friend_id=OuterRef('pk')).order_by('-id').annotate(preview=Substr('output', 1, 120)).values('preview')[:1]
            friends_raw = list(rows.annotate(last_message=Subquery(latest)).order_by(*order)[items_count:items_count+size+1])
            friends = []
            for friend in friends_raw[:size]:
                character = friend.character
                author =character.author
                friends.append({
                    'id':friend.id,
                    'last_message': friend.last_message or '', 'updated_at': friend.update_time.isoformat(),
                    'character': {
                        'id': character.id,
                        'name': character.name,
                        'profile': character.profile,
                        'photo': character.photo.url if character.photo else '',
                        'background_image': character.background_image.url if character.background_image else '',
                        'author':{
                            'user_id':author.user_id,
                            'username':author.user.username,
                            'photo':author.photo.url if author.photo else '',
                        }
                    },
                })
            return Response({
                'result': 'success',
                'friends': friends, 'has_more': len(friends_raw) > size, 'query': query
            })
        except (TypeError, ValueError) as error:
            return Response({'result': str(error)}, status=400)
        except:
            return Response({
                'result': '系统异常，请稍后重试',
            })
