#前端获取存储的信息
from django.db.models import Q
from django.utils.dateparse import parse_datetime
from django.utils.timezone import is_aware
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.friend import Message


class GetHistoryView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        try:
            friend_id = int(request.query_params.get('friend_id'))
            last_message_id = max(0, int(request.query_params.get('last_message_id', 0)))
        except (TypeError, ValueError):
            return Response({'result': '好友或分页参数无效'}, status=400)
        if friend_id < 1:
            return Response({'result': '好友参数无效'}, status=400)

        queryset = Message.objects.filter(friend_id=friend_id, friend__me__user=request.user)
        cursor_time_raw = request.query_params.get('last_message_time')
        if last_message_id:
            if cursor_time_raw:
                try:
                    cursor_time = parse_datetime(cursor_time_raw)
                except ValueError:
                    cursor_time = None
                if not cursor_time or not is_aware(cursor_time):
                    return Response({'result': '历史消息游标时间无效'}, status=400)
                queryset = queryset.filter(
                    Q(create_time__lt=cursor_time)
                    | Q(create_time=cursor_time, id__lt=last_message_id)
                )
            else:
                # Keep compatibility with clients that still paginate by id.
                queryset = queryset.filter(id__lt=last_message_id)

        rows = list(queryset.order_by('-create_time', '-id')[:20])
        messages = [{
            'id': item.id,
            'user_message': item.user_message,
            'output': item.output,
            'source': item.source,
            'created_at': item.create_time.isoformat(),
        } for item in rows]
        return Response({
            'result': 'success',
            'messages': messages,
            'has_more': len(messages) == 20,
        })
