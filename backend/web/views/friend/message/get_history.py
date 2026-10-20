#前端获取存储的信息
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.friend import Message


class GetHistoryView(APIView):
    permission_classes = (IsAuthenticated,)
    def get(self, request):
        try:
            last_message_id = max(0, int(request.query_params.get('last_message_id', 0)))
            friend_id = request.query_params.get('friend_id')
            queryset = Message.objects.filter(friend_id=friend_id,friend__me__user=request.user)
            if last_message_id >0:
                queryset = queryset.filter(id__lt=last_message_id)
            messages_raw = queryset.order_by('-id')[:20]
            messages=[]
            for m in messages_raw:
                messages.append({
                    'id': m.id,
                    'user_message': m.user_message,
                    'output': m.output,
                    'created_at': m.create_time.isoformat(),
                })
            return Response({
                'result': 'success',
                'messages': messages,
                'has_more': len(messages) == 20,
            })
        except (TypeError, ValueError):
            return Response({'result': '分页参数无效'}, status=400)
        except Exception as e:
            print(e)
            return Response({
                'result': '系统异常，请稍后重试',
            })
