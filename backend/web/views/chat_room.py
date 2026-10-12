from django.shortcuts import get_object_or_404
from django.utils.timezone import now
from datetime import timedelta
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.collaboration import ChatRoom, ChatRoomMember, ChatRoomMessage
from web.models.user import UserProfile


def _room(item):
    online_since = now() - timedelta(seconds=45)
    return {'id': item.id, 'name': item.name, 'description': item.description, 'is_public': item.is_public,
            'owner_id': item.owner.user_id, 'member_count': item.members.filter(last_seen_at__gte=online_since).count(),
            'online_count': item.members.filter(last_seen_at__gte=online_since).count(), 'last_message_at': item.last_message_at.isoformat()}


def _message(item):
    return {'id': item.id, 'content': item.content, 'message_type': item.message_type,
            'sender': {'id': item.sender.user_id, 'username': item.sender.user.username, 'photo': item.sender.photo.url if item.sender and item.sender.photo else None} if item.sender else None,
            'created_at': item.created_at.isoformat()}


class ChatRoomListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile = get_object_or_404(UserProfile, user=request.user)
        if not ChatRoom.objects.exists(): ChatRoom.objects.create(owner=profile, name='公共大厅', description='欢迎来到在线聊天室')
        rooms = ChatRoom.objects.filter(is_public=True)[:50]
        return Response({'result': 'success', 'rooms': [_room(item) for item in rooms]})

    def post(self, request):
        profile = get_object_or_404(UserProfile, user=request.user)
        name = str(request.data.get('name') or '').strip()
        if not name: return Response({'result': '聊天室名称不能为空'}, status=400)
        room = ChatRoom.objects.create(owner=profile, name=name[:100], description=str(request.data.get('description') or '')[:300], is_public=True)
        ChatRoomMember.objects.get_or_create(room=room, user=profile, defaults={'nickname': request.user.username})
        return Response({'result': 'success', 'room': _room(room)}, status=201)


class ChatRoomJoinView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, room_id):
        room = get_object_or_404(ChatRoom, id=room_id)
        profile = get_object_or_404(UserProfile, user=request.user)
        member, _ = ChatRoomMember.objects.get_or_create(room=room, user=profile, defaults={'nickname': request.user.username})
        member.last_seen_at = now()
        member.save(update_fields=['last_seen_at'])
        return Response({'result': 'success'})


class ChatRoomDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, room_id):
        room = get_object_or_404(ChatRoom, id=room_id, owner__user=request.user)
        room.delete()
        return Response({'result': 'success'})


class ChatRoomMessagesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, room_id):
        room = get_object_or_404(ChatRoom, id=room_id)
        after = int(request.query_params.get('after', 0) or 0)
        messages = room.messages.select_related('sender__user').filter(id__gt=after).order_by('id')[:100]
        return Response({'result': 'success', 'messages': [_message(item) for item in messages]})

    def post(self, request, room_id):
        room = get_object_or_404(ChatRoom, id=room_id)
        profile = get_object_or_404(UserProfile, user=request.user)
        member, _ = ChatRoomMember.objects.get_or_create(room=room, user=profile, defaults={'nickname': request.user.username})
        member.last_seen_at = now()
        member.save(update_fields=['last_seen_at'])
        content = str(request.data.get('content') or '').strip()
        message_type = request.data.get('message_type', 'text')
        if not content or len(content) > 2000 or message_type not in ('text', 'emoji'):
            return Response({'result': '消息内容无效'}, status=400)
        item = ChatRoomMessage.objects.create(room=room, sender=profile, content=content, message_type=message_type)
        room.last_message_at = now(); room.save(update_fields=['last_message_at'])
        return Response({'result': 'success', 'message': _message(item)})
