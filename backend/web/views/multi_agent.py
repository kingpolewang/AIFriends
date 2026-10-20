import random
import json
import logging
import uuid
import time
from datetime import timedelta

from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.utils.timezone import now
from django.db import transaction, IntegrityError
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.exceptions import ValidationError

from web.models.collaboration import MultiAgentMessage, MultiAgentParticipant, MultiAgentRoom, MultiAgentRun
from web.models.character import Character
from web.models.user import UserProfile
from web.services.ai_sse import AIServiceError, completion_url, normalize_api_key, resolve_credentials, safe_error_text, stream_chat_completion
from web.services.multi_agent_permissions import CanUseMultiAgent, can_use_multi_agent
from web.services.multi_agent_runs import ACTIVE_STATUSES, DiscussionStopped, RunController, UpstreamPump, active_run, expire_runs, run_info
from web.services.multi_agent_schema import require_multi_agent_schema

MODEL_CHOICES = ['deepseek-chat', 'deepseek-reasoner', 'qwen-plus', 'gpt-4o-mini', 'u2-flash', 'u2-med']
logger = logging.getLogger(__name__)


class SSERenderer(BaseRenderer):
    media_type = 'text/event-stream'
    format = 'sse'

    def render(self, data, accepted_media_type=None, renderer_context=None):
        # StreamingHttpResponse bypasses this renderer; ordinary error responses
        # must still be valid JSON when the client requests text/event-stream.
        return json.dumps(data, ensure_ascii=False).encode('utf-8')


def _can_configure(request):
    if not hasattr(request, '_multi_agent_allowed'):
        request._multi_agent_allowed = can_use_multi_agent(request.user)
    return request._multi_agent_allowed


class MultiAgentAPIView(APIView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if _can_configure(request):
            require_multi_agent_schema()


def _message(item):
    return {'id': item.id, 'speaker_type': item.speaker_type, 'speaker_name': item.speaker_name,
            'content': item.content, 'participant_id': item.participant_id, 'turn_number': item.turn_number,
            'status': item.status, 'streaming': item.status == 'streaming',
            'created_at': item.created_at.isoformat()}


_RUN_UNSET = object()


def _room(room, request, current_run=_RUN_UNSET):
    return {'id': room.id, 'name': room.name, 'topic': room.topic, 'system_prompt': room.system_prompt,
            'model_name': room.model_name, 'agent_count': room.agent_count, 'interval_seconds': room.interval_seconds,
            'flow_mode': room.flow_mode, 'turn_order': room.turn_order, 'is_active': room.is_active,
            'owner_id': room.owner.user_id, 'can_configure': _can_configure(request) and (room.owner.user_id == request.user.id or request.user.is_staff),
            'active_run': run_info(active_run(room) if current_run is _RUN_UNSET else current_run, request.user),
            'participants': [{'id': p.id, 'name': p.display_name, 'character_id': p.character_id, 'model_name': p.model_name,
                              'api_base': p.api_base, 'has_custom_api_key': bool(p.api_key), 'use_system_api': p.use_system_api,
                              'system_prompt': p.system_prompt, 'order_number': p.order_number, 'enabled': p.enabled}
                             for p in room.participants.all()]}


def _model_name(value, default=''):
    model = str(value or default).strip()
    if len(model) > 80 or '\n' in model or '\r' in model:
        raise ValidationError({'result': '模型 ID 须为不超过80个字符的单行文本'})
    return model


def _validate_payload(data, room=None):
    try:
        count = max(1, min(8, int(data.get('agent_count', room.agent_count if room else 2) or 2)))
        interval = max(0, min(3600, int(data.get('interval_seconds', room.interval_seconds if room else 0) or 0)))
    except (ValueError, TypeError):
        raise ValidationError({'result': 'Agent 数量和间隔必须是整数'}) from None
    model = _model_name(data.get('model_name', room.model_name if room else 'deepseek-chat'), 'deepseek-chat')
    return count, interval, model


def _bool(value, default=False):
    if value is None:
        return default
    return value if isinstance(value, bool) else str(value).lower() in ('1', 'true', 'yes')


def _participant_values(item, previous=None):
    try:
        provided_key = normalize_api_key(item.get('api_key'))
        saved_key = provided_key or (previous.api_key if previous and not _bool(item.get('clear_api_key')) else '')
        custom_base = str(item.get('api_base', previous.api_base if previous else '') or '').strip()
        if len(custom_base) > 500 or len(saved_key) > 500:
            raise AIServiceError('API 地址或密钥过长，请检查是否粘贴了其他内容', 'configuration')
        if custom_base:
            custom_base = completion_url(custom_base)
        use_system = _bool(item.get('use_system_api'), not (custom_base or saved_key)) and not (custom_base or saved_key)
        # Validate custom configuration only; system keys remain server-side.
        if not use_system:
            resolve_credentials(custom_base, saved_key, False)
    except AIServiceError as exc:
        raise ValidationError({'result': str(exc)}) from None
    return {'api_base': custom_base, 'api_key': saved_key, 'use_system_api': use_system,
            'model_name': _model_name(item.get('model_name', previous.model_name if previous else ''))}


def _save_participants(room, items):
    if not isinstance(items, list) or len(items) > 8:
        raise ValidationError({'result': '参与者必须是最多8个 Agent 的列表'})
    existing = {str(item.id): item for item in room.participants.all()}
    prepared, seen = [], set()
    for index, item in enumerate(items[:8]):
        if not isinstance(item, dict):
            raise ValidationError({'result': 'Agent 配置格式不正确'})
        previous = existing.get(str(item.get('id')))
        if previous and previous.id in seen:
            raise ValidationError({'result': '同一 Agent 不能重复配置'})
        if previous:
            seen.add(previous.id)
        values = _participant_values(item, previous)
        character_id = item.get('character_id', previous.character_id if previous else None)
        character = Character.objects.filter(id=character_id).first() if character_id else None
        name = str(item.get('name') or (previous.display_name if previous else None) or (character.name if character else f'Agent {index + 1}')).strip()[:100]
        values.update(character=character, display_name=name,
                      system_prompt=str(item.get('system_prompt', previous.system_prompt if previous else '') or '')[:10000],
                      order_number=index, enabled=_bool(item.get('enabled'), previous.enabled if previous else True))
        prepared.append((previous, values))
    with transaction.atomic():
        keep = []
        for previous, values in prepared:
            if previous:
                for key, value in values.items():
                    setattr(previous, key, value)
                previous.save()
                keep.append(previous.id)
            else:
                keep.append(MultiAgentParticipant.objects.create(room=room, **values).id)
        room.participants.exclude(id__in=keep).delete()


class MultiAgentConnectionTestView(APIView):
    permission_classes = [IsAuthenticated, CanUseMultiAgent]

    def post(self, request):
        previous = None
        participant_id = request.data.get('id')
        if participant_id:
            participants = MultiAgentParticipant.objects.filter(room__owner__user=request.user)
            if request.user.is_staff:
                participants = MultiAgentParticipant.objects.all()
            previous = get_object_or_404(participants, id=participant_id)
        values = _participant_values(request.data, previous)
        model = values['model_name'] or _model_name(request.data.get('default_model'), 'deepseek-chat')
        try:
            iterator, response = stream_chat_completion([{'role': 'user', 'content': '请只回复 OK'}], model,
                api_base=values['api_base'], api_key=values['api_key'], use_system_api=values['use_system_api'], timeout=(10, 30))
            try:
                sample = next(iter(iterator), '')
                if not sample:
                    raise AIServiceError('模型未返回回复正文', 'empty_response')
            finally:
                if hasattr(iterator, 'close'):
                    iterator.close()
                response.close()
            return Response({'result': 'success', 'model': model, 'sample': sample[:100], 'stream': True,
                             'api_source': 'system' if values['use_system_api'] else 'custom'})
        except AIServiceError as exc:
            return Response({'result': str(exc), 'code': exc.code, 'upstream_status': exc.status}, status=400)


class MultiAgentRoomListView(MultiAgentAPIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _can_configure(request):
            return Response({'result': 'success', 'models': MODEL_CHOICES, 'can_use_multi_agent': False,
                             'can_configure': False, 'rooms': []})
        rooms = list(MultiAgentRoom.objects.filter(is_active=True).select_related('owner__user').prefetch_related('participants'))
        runs = MultiAgentRun.objects.filter(room_id__in=[room.id for room in rooms], status__in=ACTIVE_STATUSES,
            lease_expires_at__gt=now()).select_related('initiator', 'room__owner')
        runs_by_room = {run.room_id: run for run in runs}
        return Response({'result': 'success', 'models': MODEL_CHOICES, 'can_use_multi_agent': True, 'can_configure': True,
                         'rooms': [_room(item, request, runs_by_room.get(item.id)) for item in rooms]})

    def post(self, request):
        if not _can_configure(request):
            return Response({'result': '没有配置多 Agent 聊天室的权限'}, status=403)
        count, interval, model = _validate_payload(request.data)
        profile = get_object_or_404(UserProfile, user=request.user)
        with transaction.atomic():
            room = MultiAgentRoom.objects.create(owner=profile, name=str(request.data.get('name') or '新建多 Agent 房间')[:100],
                topic=str(request.data.get('topic') or '')[:500], system_prompt=str(request.data.get('system_prompt') or '')[:20000],
                model_name=model, agent_count=count, interval_seconds=interval,
                flow_mode=request.data.get('flow_mode') if request.data.get('flow_mode') in ('round_robin', 'moderated', 'free') else 'round_robin',
                turn_order=request.data.get('turn_order') if request.data.get('turn_order') in ('configured', 'round_robin', 'random') else 'configured')
            items = request.data.get('participants') or [{'name': f'Agent {index + 1}'} for index in range(count)]
            _save_participants(room, items)
        return Response({'result': 'success', 'room': _room(room, request)}, status=201)


class MultiAgentRoomDetailView(MultiAgentAPIView):
    permission_classes = [IsAuthenticated, CanUseMultiAgent]

    @transaction.atomic
    def patch(self, request, room_id):
        rooms = MultiAgentRoom.objects.all() if request.user.is_staff else MultiAgentRoom.objects.filter(owner__user=request.user)
        room = get_object_or_404(rooms, id=room_id)
        if not _can_configure(request):
            return Response({'result': '没有配置权限'}, status=403)
        expire_runs(room)
        if active_run(room):
            return Response({'result': '请先打断当前讨论，再修改房间配置'}, status=409)
        count, interval, model = _validate_payload(request.data, room)
        for field in ('name', 'topic', 'system_prompt'):
            if field in request.data:
                setattr(room, field, str(request.data.get(field) or '')[:{'name': 100, 'topic': 500, 'system_prompt': 20000}[field]])
        room.agent_count, room.interval_seconds, room.model_name = count, interval, model
        if request.data.get('flow_mode') in ('round_robin', 'moderated', 'free'): room.flow_mode = request.data['flow_mode']
        if request.data.get('turn_order') in ('configured', 'round_robin', 'random'): room.turn_order = request.data['turn_order']
        room.updated_at = now(); room.save()
        if 'participants' in request.data: _save_participants(room, request.data.get('participants') or [])
        return Response({'result': 'success', 'room': _room(room, request)})

    def delete(self, request, room_id):
        room = get_object_or_404(MultiAgentRoom, id=room_id, owner__user=request.user)
        room.delete(); return Response({'result': 'success'})


class MultiAgentMessageView(MultiAgentAPIView):
    permission_classes = [IsAuthenticated, CanUseMultiAgent]
    renderer_classes = [JSONRenderer, SSERenderer]

    def get(self, request, room_id):
        room = get_object_or_404(MultiAgentRoom, id=room_id)
        expire_runs(room)
        return Response({'result': 'success', 'active_run': run_info(active_run(room), request.user), 'messages': [_message(item) for item in room.messages.select_related('participant').order_by('-id')[:100][::-1]]})

    def post(self, request, room_id):
        room = get_object_or_404(MultiAgentRoom, id=room_id, is_active=True)
        text = str(request.data.get('message') or '').strip()
        if not text: return Response({'result': '消息不能为空'}, status=400)
        latest = room.messages.filter(speaker_type='agent').order_by('-id').first()
        if latest and room.interval_seconds and latest.created_at > now() - timedelta(seconds=room.interval_seconds):
            return Response({'result': '请稍候再开始下一轮对话', 'retry_after': room.interval_seconds}, status=429)
        participants = list(room.participants.filter(enabled=True)[:room.agent_count])
        if not participants:
            if room.participants.exists():
                return Response({'result': '请至少启用一位 Agent，已保存的 API 配置会保留'}, status=400)
            _save_participants(room, [{'name': f'Agent {index + 1}'} for index in range(room.agent_count)])
            participants = list(room.participants.filter(enabled=True)[:room.agent_count])
        try:
            requested_id = uuid.UUID(str(request.data['run_id'])) if request.data.get('run_id') else uuid.uuid4()
        except (ValueError, TypeError):
            return Response({'result': '讨论编号无效'}, status=400)
        try:
            with transaction.atomic():
                expire_runs(room)
                run = MultiAgentRun.objects.create(id=requested_id, room=room, initiator=get_object_or_404(UserProfile, user=request.user))
                turn = (room.messages.order_by('-turn_number').values_list('turn_number', flat=True).first() or 0) + 1
                human = MultiAgentMessage.objects.create(room=room, run=run, speaker_type='human', speaker_name=request.user.username, content=text[:20000], turn_number=turn)
        except IntegrityError:
            return Response({'result': '房间已有正在进行的讨论，请暂停或打断后再发送', 'active_run': run_info(active_run(room), request.user)}, status=409)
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
        recent = list(room.messages.filter(speaker_type__in=['human', 'agent']).exclude(status__in=['streaming', 'failed']).order_by('-id')[:24])[::-1]
        controller = RunController(run)
        def emit(kind, **values):
            return f"data: {json.dumps({'type': kind, **values}, ensure_ascii=False)}\n\n"

        def discussion():
            created = []
            failed_agents = set()
            # A comment frame flushes immediately and lets the browser/proxy
            # know that this is an open SSE stream before the model responds.
            yield ': multi-agent stream connected\n\n'
            yield emit('run_started', run=run_info(run, request.user), human_message=_message(human))
            total_rounds = len(participant_rounds)
            for round_index, round_participants in enumerate(participant_rounds, start=1):
                total = len(round_participants)
                for agent_index, participant in enumerate(round_participants, start=1):
                    if participant.id in failed_agents:
                        continue
                    for kind, value in controller.wait(force=True):
                        yield emit('run_state', run_id=str(run.id), status=value) if kind == 'state' else ': discussion heartbeat\n\n'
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
                              f"{participant.system_prompt}\n{flow_instruction}\n请用中文简洁回应，禁止空回复。")
                    conversation = [{'role': 'system', 'content': prompt}]
                    conversation.extend({'role': 'user' if m.speaker_type == 'human' else 'assistant',
                                         'content': f'{m.speaker_name}: {m.content}'} for m in recent)
                    if not recent or recent[-1].speaker_type != 'human':
                        conversation.append({'role': 'user', 'content': f'请结合以上讨论，以{participant.display_name}的身份继续回答：{text}'})
                    yield f": agent {agent_index}/{total} round {round_index}/{total_rounds}\n\n"
                    MultiAgentRun.objects.filter(pk=run.id).update(current_speaker=participant.display_name)
                    item = MultiAgentMessage.objects.create(room=room, run=run, participant=participant, status='streaming', speaker_type='agent', speaker_name=participant.display_name, content='', turn_number=turn)
                    yield emit('agent_start', message=_message(item), speaker_name=participant.display_name, agent_index=agent_index, total_agents=total, round_index=round_index, total_rounds=total_rounds)
                    output = ''
                    failure = None
                    pump = None
                    last_save = 0
                    interrupted = False
                    try:
                        pump = UpstreamPump(lambda: stream_chat_completion(conversation, participant.model_name or room.model_name,
                            api_base=participant.api_base, api_key=participant.api_key, use_system_api=participant.use_system_api))
                        for kind, value in pump.events(controller):
                            if kind == 'delta':
                                output += value
                                if time.monotonic() - last_save >= 1:
                                    MultiAgentMessage.objects.filter(pk=item.id).update(content=output[:20000])
                                    last_save = time.monotonic()
                                yield emit('delta', speaker_name=participant.display_name, content=value, round_index=round_index)
                            elif kind == 'state':
                                MultiAgentMessage.objects.filter(pk=item.id).update(content=output[:20000])
                                yield emit('run_state', run_id=str(run.id), status=value)
                            else:
                                yield ': discussion heartbeat\n\n'
                        if not output.strip():
                            raise AIServiceError('模型没有返回回复正文', 'empty_response')
                    except (DiscussionStopped, GeneratorExit):
                        interrupted = True
                        raise
                    except Exception as exc:
                        failure = exc if isinstance(exc, AIServiceError) else AIServiceError('内部调用异常，请联系管理员检查服务器日志', 'internal_error')
                        message = safe_error_text(failure, participant.api_key)
                        logger.warning('Multi-agent failure room=%s agent=%s model=%s code=%s status=%s exception=%s',
                            room.id, participant.id, safe_error_text(participant.model_name or room.model_name, participant.api_key),
                            failure.code, failure.status, type(exc).__name__)
                        failed_agents.add(participant.id)
                        yield f"data: {json.dumps({'type': 'agent_error', 'speaker_name': participant.display_name, 'error': message, 'code': failure.code, 'upstream_status': failure.status, 'round_index': round_index}, ensure_ascii=False)}\n\n"
                        output = f'{output[:19500]}\n\n[输出中断：{message}]' if output else f'调用失败：{message}'
                    finally:
                        if pump:
                            pump.close()
                        interrupted = interrupted or controller.status(force=True) == 'stopped'
                        item.content = output[:20000]
                        item.status = 'interrupted' if interrupted else 'failed' if failure else 'completed'
                        item.speaker_type = 'system' if failure else 'agent'
                        MultiAgentMessage.objects.filter(pk=item.id).update(content=item.content, status=item.status, speaker_type=item.speaker_type)
                    if interrupted:
                        raise DiscussionStopped()
                    created.append(_message(item))
                    if not failure:
                        recent.append(item)
                    yield f"data: {json.dumps({'type': 'agent_done', 'message': _message(item), 'round_index': round_index}, ensure_ascii=False)}\n\n"
            MultiAgentRoom.objects.filter(pk=room.id).update(updated_at=now())
            while True:
                for kind, value in controller.wait(force=True):
                    yield emit('run_state', run_id=str(run.id), status=value) if kind == 'state' else ': discussion heartbeat\n\n'
                if controller.finish('completed'):
                    break
            yield f"data: {json.dumps({'type': 'done', 'messages': created, 'failed_agents': len(failed_agents)}, ensure_ascii=False)}\n\n"

        def event_stream():
            try:
                yield from discussion()
            except DiscussionStopped:
                yield emit('run_stopped', run_id=str(run.id), status='stopped')
            finally:
                controller.finish('stopped')
                room.messages.filter(run=run, status='streaming').update(status='interrupted')
        response = StreamingHttpResponse(event_stream(), content_type='text/event-stream; charset=utf-8')
        response['Cache-Control'] = 'no-cache'
        response['X-Accel-Buffering'] = 'no'
        response['Connection'] = 'keep-alive'
        response['Content-Encoding'] = 'identity'
        return response


class MultiAgentRunControlView(MultiAgentAPIView):
    permission_classes = [IsAuthenticated, CanUseMultiAgent]

    def post(self, request, room_id):
        try:
            run_id = uuid.UUID(str(request.data.get('run_id')))
        except (ValueError, TypeError):
            return Response({'result': '讨论编号无效'}, status=400)
        run = get_object_or_404(MultiAgentRun.objects.select_related('room__owner', 'initiator'), id=run_id, room_id=room_id)
        if not run_info(run, request.user)['can_control']:
            return Response({'result': '只有本轮发起人、房主或管理员可以控制讨论'}, status=403)
        action = request.data.get('action')
        if action not in ('pause', 'resume', 'stop'):
            return Response({'result': '不支持的讨论操作'}, status=400)
        source = ('running',) if action == 'pause' else ('paused',) if action == 'resume' else ACTIVE_STATUSES
        target = {'pause': 'paused', 'resume': 'running', 'stop': 'stopped'}[action]
        values = {'status': target, 'updated_at': now()}
        if action == 'stop':
            values['finished_at'] = now()
        with transaction.atomic():
            MultiAgentRun.objects.filter(pk=run.id, status__in=source).update(**values)
            if action == 'stop':
                run.messages.filter(status='streaming').update(status='interrupted')
        run.refresh_from_db()
        return Response({'result': 'success', 'run': run_info(run, request.user)})
