import random
import json
from datetime import timedelta

from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.utils.timezone import now
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.collaboration import MultiAgentMessage, MultiAgentParticipant, MultiAgentRoom
from web.models.character import Character
from web.models.user import UserProfile
from web.services.ai_sse import stream_chat_completion

MODEL_CHOICES = ['deepseek-chat', 'deepseek-reasoner', 'qwen-plus', 'gpt-4o-mini']


class SSERenderer(BaseRenderer):
    media_type = 'text/event-stream'
    format = 'sse'

    def render(self, data, accepted_media_type=None, renderer_context=None):
        return data


def _can_configure(request):
    return request.user.is_staff or UserProfile.objects.filter(user=request.user, can_configure_multi_agent=True).exists()


def _message(item):
    return {'id': item.id, 'speaker_type': item.speaker_type, 'speaker_name': item.speaker_name,
            'content': item.content, 'participant_id': item.participant_id, 'turn_number': item.turn_number,
            'created_at': item.created_at.isoformat()}


def _room(room, request):
    return {'id': room.id, 'name': room.name, 'topic': room.topic, 'system_prompt': room.system_prompt,
            'model_name': room.model_name, 'agent_count': room.agent_count, 'interval_seconds': room.interval_seconds,
            'flow_mode': room.flow_mode, 'turn_order': room.turn_order, 'is_active': room.is_active,
            'owner_id': room.owner.user_id, 'can_configure': _can_configure(request) and (room.owner.user_id == request.user.id or request.user.is_staff),
            'participants': [{'id': p.id, 'name': p.display_name, 'character_id': p.character_id, 'model_name': p.model_name,
                              'api_base': p.api_base, 'has_custom_api_key': bool(p.api_key), 'use_system_api': p.use_system_api,
                              'system_prompt': p.system_prompt, 'order_number': p.order_number, 'enabled': p.enabled}
                             for p in room.participants.all()]}


def _validate_payload(data):
    count = max(1, min(8, int(data.get('agent_count', 2) or 2)))
    interval = max(0, min(3600, int(data.get('interval_seconds', 0) or 0)))
    model = data.get('model_name', 'deepseek-chat')
    return count, interval, model if model in MODEL_CHOICES else 'deepseek-chat'


def _save_participants(room, items):
    existing = {str(item.id): item for item in room.participants.all()}
    room.participants.all().delete()
    for index, item in enumerate(items[:8]):
        if not isinstance(item, dict):
            continue
        character = Character.objects.filter(id=item.get('character_id')).first() if item.get('character_id') else None
        name = str(item.get('name') or (character.name if character else f'Agent {index + 1}')).strip()[:100]
        previous = existing.get(str(item.get('id')))
        provided_key = str(item.get('api_key') or '').strip()
        saved_key = provided_key or (previous.api_key if previous else '')
        custom_base = str(item.get('api_base') or '').strip()[:500]
        has_custom_credentials = bool(saved_key or custom_base)
        MultiAgentParticipant.objects.create(room=room, character=character, display_name=name,
                                             model_name=str(item.get('model_name') or '')[:80],
                                             api_base=custom_base,
                                             api_key=saved_key[:500],
                                             use_system_api=bool(item.get('use_system_api', not has_custom_credentials)) and not has_custom_credentials,
                                             system_prompt=str(item.get('system_prompt') or '')[:10000],
                                             order_number=index, enabled=bool(item.get('enabled', True)))


class MultiAgentRoomListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        rooms = MultiAgentRoom.objects.filter(is_active=True).select_related('owner__user').prefetch_related('participants')
        return Response({'result': 'success', 'models': MODEL_CHOICES, 'can_configure': _can_configure(request),
                         'rooms': [_room(item, request) for item in rooms]})

    def post(self, request):
        if not _can_configure(request):
            return Response({'result': '没有配置多 Agent 聊天室的权限'}, status=403)
        count, interval, model = _validate_payload(request.data)
        profile = get_object_or_404(UserProfile, user=request.user)
        room = MultiAgentRoom.objects.create(owner=profile, name=str(request.data.get('name') or '新建多 Agent 房间')[:100],
            topic=str(request.data.get('topic') or '')[:500], system_prompt=str(request.data.get('system_prompt') or '')[:20000],
            model_name=model, agent_count=count, interval_seconds=interval,
            flow_mode=request.data.get('flow_mode') if request.data.get('flow_mode') in ('round_robin', 'moderated', 'free') else 'round_robin',
            turn_order=request.data.get('turn_order') if request.data.get('turn_order') in ('configured', 'round_robin', 'random') else 'configured')
        items = request.data.get('participants') or []
        if not items:
            items = [{'name': f'Agent {index + 1}'} for index in range(count)]
        _save_participants(room, items)
        return Response({'result': 'success', 'room': _room(room, request)}, status=201)


class MultiAgentRoomDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, room_id):
        room = get_object_or_404(MultiAgentRoom, id=room_id, owner__user=request.user)
        if not _can_configure(request):
            return Response({'result': '没有配置权限'}, status=403)
        count, interval, model = _validate_payload(request.data)
        for field in ('name', 'topic', 'system_prompt'):
            if field in request.data:
                setattr(room, field, str(request.data.get(field) or '')[:20000])
        room.agent_count, room.interval_seconds, room.model_name = count, interval, model
        if request.data.get('flow_mode') in ('round_robin', 'moderated', 'free'): room.flow_mode = request.data['flow_mode']
        if request.data.get('turn_order') in ('configured', 'round_robin', 'random'): room.turn_order = request.data['turn_order']
        room.updated_at = now(); room.save()
        if 'participants' in request.data: _save_participants(room, request.data.get('participants') or [])
        return Response({'result': 'success', 'room': _room(room, request)})

    def delete(self, request, room_id):
        room = get_object_or_404(MultiAgentRoom, id=room_id, owner__user=request.user)
        room.delete(); return Response({'result': 'success'})


class MultiAgentMessageView(APIView):
    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONRenderer, SSERenderer]

    def get(self, request, room_id):
        room = get_object_or_404(MultiAgentRoom, id=room_id)
        return Response({'result': 'success', 'messages': [_message(item) for item in room.messages.select_related('participant').order_by('-id')[:100][::-1]]})

    def post(self, request, room_id):
        room = get_object_or_404(MultiAgentRoom, id=room_id, is_active=True)
        text = str(request.data.get('message') or '').strip()
        if not text: return Response({'result': '消息不能为空'}, status=400)
        latest = room.messages.filter(speaker_type='agent').order_by('-id').first()
        if latest and room.interval_seconds and latest.created_at > now() - timedelta(seconds=room.interval_seconds):
            return Response({'result': '请稍候再开始下一轮对话', 'retry_after': room.interval_seconds}, status=429)
        turn = (room.messages.order_by('-turn_number').values_list('turn_number', flat=True).first() or 0) + 1
        MultiAgentMessage.objects.create(room=room, speaker_type='human', speaker_name=request.user.username, content=text[:20000], turn_number=turn)
        participants = list(room.participants.filter(enabled=True)[:room.agent_count])
        if not participants:
            _save_participants(room, [{'name': f'Agent {index + 1}'} for index in range(room.agent_count)])
            participants = list(room.participants.filter(enabled=True)[:room.agent_count])
        # The order setting has a concrete meaning:
        #   configured   every enabled agent answers in the configured list order
        #   round_robin  one agent answers per user turn, rotating through the list
        #   random       every enabled agent answers once in a shuffled order
        # Free discussion deliberately gets two passes so agents can actually
        # respond to each other instead of stopping after the first sentence.
        if room.flow_mode == 'free':
            free_order = participants[:]
            if room.turn_order == 'random':
                random.shuffle(free_order)
            elif room.turn_order == 'round_robin' and free_order:
                start = (turn - 1) % len(free_order)
                free_order = free_order[start:] + free_order[:start]
            second_order = free_order[1:] + free_order[:1] if room.turn_order == 'round_robin' else free_order[:]
            participant_rounds = [free_order, second_order]
        elif room.turn_order == 'round_robin':
            index = (turn - 1) % len(participants)
            participant_rounds = [[participants[index]]]
        else:
            ordered = participants[:]
            if room.turn_order == 'random':
                random.shuffle(ordered)
            participant_rounds = [ordered]
        recent = list(room.messages.order_by('-id')[:24])[::-1]
        def event_stream():
            created = []
            # A comment frame flushes immediately and lets the browser/proxy
            # know that this is an open SSE stream before the model responds.
            yield ': multi-agent stream connected\n\n'
            total_rounds = len(participant_rounds)
            for round_index, round_participants in enumerate(participant_rounds, start=1):
                total = len(round_participants)
                for agent_index, participant in enumerate(round_participants, start=1):
                    if room.flow_mode == 'free':
                        flow_instruction = ('这是自由讨论的第 %s/%s 轮。必须主动回应最近一位 Agent 的观点，补充新信息、提出追问或表达不同意见。'
                                            '即使用户没有继续发言，也要完成本轮讨论；不要说“等待下一位”，必须输出有内容的中文观点。') % (round_index, total_rounds)
                    elif room.flow_mode == 'moderated':
                        flow_instruction = '这是主持串联流程：先承接上一位发言，再给出清晰、可执行的观点。'
                    elif room.turn_order == 'round_robin':
                        flow_instruction = '这是循环轮换流程：本轮只由你发言，围绕用户问题给出独立且具体的回应。'
                    else:
                        flow_instruction = '这是按配置顺序的轮流发言流程：围绕用户问题给出独立且具体的回应。'
                    prompt = (f"你是{participant.display_name}。主题：{room.topic or '开放讨论'}。{room.system_prompt}\n"
                              f"{participant.system_prompt}\n{flow_instruction}\n请用中文简洁回应，禁止空回复。\n对话："
                              + '\n'.join(f'{m.speaker_name}: {m.content}' for m in recent))
                    yield f": agent {agent_index}/{total} round {round_index}/{total_rounds}\n\n"
                    yield f"data: {json.dumps({'type': 'agent_start', 'speaker_name': participant.display_name, 'agent_index': agent_index, 'total_agents': total, 'round_index': round_index, 'total_rounds': total_rounds}, ensure_ascii=False)}\n\n"
                    output = ''
                    try:
                        iterator, response = stream_chat_completion(
                            [{'role': 'system', 'content': prompt}], participant.model_name or room.model_name,
                            api_base=participant.api_base, api_key=participant.api_key,
                            use_system_api=participant.use_system_api,
                        )
                        try:
                            for delta in iterator:
                                output += delta
                                yield f"data: {json.dumps({'type': 'delta', 'speaker_name': participant.display_name, 'content': delta, 'round_index': round_index}, ensure_ascii=False)}\n\n"
                        finally:
                            response.close()
                    except Exception:
                        output = f'我是{participant.display_name}，围绕“{room.topic or text[:24]}”收到你的消息。当前模型暂不可用，我会保留这轮讨论。'
                        yield f"data: {json.dumps({'type': 'delta', 'speaker_name': participant.display_name, 'content': output, 'round_index': round_index}, ensure_ascii=False)}\n\n"
                    if not output.strip():
                        output = f'我是{participant.display_name}，我会继续围绕“{room.topic or text[:24]}”补充观点。'
                        yield f"data: {json.dumps({'type': 'delta', 'speaker_name': participant.display_name, 'content': output, 'round_index': round_index}, ensure_ascii=False)}\n\n"
                    item = MultiAgentMessage.objects.create(room=room, participant=participant, speaker_type='agent', speaker_name=participant.display_name, content=output[:20000], turn_number=turn)
                    created.append(_message(item))
                    recent.append(item)
                    yield f"data: {json.dumps({'type': 'agent_done', 'message': _message(item), 'round_index': round_index}, ensure_ascii=False)}\n\n"
            room.updated_at = now(); room.save(update_fields=['updated_at'])
            yield f"data: {json.dumps({'type': 'done', 'messages': created}, ensure_ascii=False)}\n\n"
        response = StreamingHttpResponse(event_stream(), content_type='text/event-stream; charset=utf-8')
        response['Cache-Control'] = 'no-cache'
        response['X-Accel-Buffering'] = 'no'
        response['Connection'] = 'keep-alive'
        response['Content-Encoding'] = 'identity'
        return response
