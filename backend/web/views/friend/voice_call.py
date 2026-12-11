"""Authenticated voice-call APIs built around the existing Friend/Message records."""
import json
import logging
import os

import requests
from datetime import timedelta
from django.db.models import Count
from django.http import HttpResponse
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_datetime
from django.utils.timezone import is_aware, now
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.friend import Friend, Message, SystemPrompt, VoiceCall
from web.services.ai_sse import safe_error_text
from web.services.voice_enrollment import VoiceServiceError, realtime_config as provider_config
from web.views.utils.photo import safe_file_url

logger = logging.getLogger(__name__)
MAX_SDP_BYTES = 128 * 1024
MAX_CALL_TURNS = 500


def voice_problem(voice, model):
    if not voice:
        return '角色尚未选择音色。请在角色编辑中选择支持通话的音色。'
    if not voice.realtime_voice_id:
        return '角色音色尚未同步到语音通话。请用原录音同步通话音色。'
    if voice.realtime_voice_model != model:
        return '角色的通话音色与当前实时模型不匹配。请用原录音重新同步。'
    return ''


def owned_friend(friend_id, user):
    try:
        friend_id = int(friend_id)
    except (TypeError, ValueError):
        raise ValidationError({'result': '好友参数无效'})
    if friend_id < 1:
        raise ValidationError({'result': '好友参数无效'})
    return get_object_or_404(Friend.objects.select_related('me__user', 'character__author', 'character__voice'),
                             pk=friend_id, me__user=user)


def conversation_instructions(friend):
    system = '\n'.join(SystemPrompt.objects.filter(title='回复').order_by('order_number')
                       .values_list('prompt', flat=True))[:5000]
    profile = str(friend.me.profile or '')[:600]
    memory = str(friend.memory or '')[:4000]
    character = str(friend.character.profile or '')[:4500]
    history = list(Message.objects.filter(friend=friend).order_by('-create_time', '-id')[:10])
    history.reverse()
    exchanges = '\n'.join(
        f"用户（{item.source}）：{item.user_message[:700]}\n{friend.character.name}：{item.output[:1000]}"
        for item in history if item.user_message or item.output
    )
    return (
        f'{system}\n\n[AI好友身份与人格]\n你是{friend.character.name}。请保持以下角色性格：\n{character}'
        f'\n\n[用户资料]\n{profile}\n\n[该好友的长期记忆]\n{memory}'
        f'\n\n[最近的共同对话]\n{exchanges or "暂无历史对话。"}'
        '\n\n请把历史和记忆当作同一个长期关系的上下文，相关时自然引用，不要声称自己是客服。'
        '采用适合语音的简短、自然表达；用户说话时认真聆听并允许其随时打断。'
    )[:24000]


def friend_data(friend, user, model='', config_error=''):
    character = friend.character
    voice = character.voice
    reason = config_error or voice_problem(voice, model)
    return {'id': friend.id, 'name': character.name,
            'photo': safe_file_url(character.photo),
            'profile': str(character.profile or '')[:500],
            'voice_name': voice.name if voice else '',
            'realtime_voice_ready': not reason,
            'realtime_voice_reason': reason,
            'editable_character_id': character.id if character.author.user_id == user.id else None}


def call_data(call, *, include_turns=False):
    data = {'id': call.id, 'friend_id': call.friend_id, 'friend_name': call.friend.character.name,
            'status': call.status, 'voice_name': call.voice_name, 'started_at': call.started_at.isoformat(),
            'connected_at': call.connected_at.isoformat() if call.connected_at else None,
            'ended_at': call.ended_at.isoformat() if call.ended_at else None,
            'duration_seconds': call.duration_seconds, 'summary': call.transcript_summary,
            'performance': call.performance,
            'turn_count': call.message_count if hasattr(call, 'message_count') else call.messages.count()}
    if include_turns:
        data['turns'] = [{'id': item.id, 'sequence': item.voice_turn_index,
                          'user_text': item.user_message, 'assistant_text': item.output,
                          'created_at': item.create_time.isoformat(), 'source': item.source}
                         for item in call.messages.order_by('voice_turn_index', 'id')[:MAX_CALL_TURNS]]
    return data


def sanitized_metrics(value):
    if not isinstance(value, dict):
        return {}
    allowed = {'connect_ms', 'asr_final_ms', 'first_response_ms', 'llm_first_token_ms',
               'first_audio_ms', 'tts_first_audio_ms', 'interrupt_ms',
               'reconnect_count', 'turn_latencies_ms'}
    output = {}
    for key in allowed:
        item = value.get(key)
        if key == 'turn_latencies_ms' and isinstance(item, list):
            output[key] = [max(0, min(600000, int(number))) for number in item[:100]
                           if isinstance(number, (int, float)) and not isinstance(number, bool)]
        elif isinstance(item, (int, float)) and not isinstance(item, bool):
            output[key] = max(0, min(600000, int(item)))
    return output


class FriendVoiceCallCollectionView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        friend_id = request.query_params.get('friend_id')
        friend = owned_friend(friend_id, request.user) if friend_id else None
        calls = VoiceCall.objects.filter(friend__me__user=request.user).select_related('friend__character').annotate(message_count=Count('messages'))
        if friend:
            calls = calls.filter(friend=friend)
        rows = list(calls.order_by('-started_at', '-id')[:50])
        profile = None
        if friend:
            try:
                _, _, model = provider_config()
            except VoiceServiceError as error:
                profile = friend_data(friend, request.user, config_error=str(error))
            else:
                profile = friend_data(friend, request.user, model)
        return Response({'result': 'success', 'friend': profile,
                         'calls': [call_data(call) for call in rows]})

    def post(self, request):
        if request.data.get('consent') is not True:
            raise ValidationError({'result': '请先确认通话转写会保存为好友聊天记录；原始音频不会保存'})
        friend_id = request.data.get('friend_id')
        if type(friend_id) is not int or friend_id < 1:
            raise ValidationError({'result': '好友参数无效'})
        friend = owned_friend(friend_id, request.user)
        try:
            _, _, model = provider_config()
        except VoiceServiceError as error:
            return Response({'result': str(error), 'code': error.code}, status=503)
        character_voice = friend.character.voice
        reason = voice_problem(character_voice, model)
        if reason:
            return Response({'result': reason, 'code': 'character_voice_not_ready'}, status=409)
        voice_name = character_voice.name
        instructions = conversation_instructions(friend)
        call = VoiceCall.objects.create(friend=friend, model_name=model, voice_name=voice_name)
        return Response({'result': 'success', 'call': call_data(call),
                         'friend': friend_data(friend, request.user, model),
                         'model': model, 'voice': character_voice.realtime_voice_id, 'voice_name': voice_name,
                         'voice_source': 'character',
                         'instructions': instructions}, status=201)


class FriendVoiceSDPView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request, call_id):
        call = get_object_or_404(VoiceCall.objects.select_related('friend__me__user'),
                                 pk=call_id, friend__me__user=request.user)
        if call.status not in ('connecting', 'active'):
            return Response({'result': '通话已结束，请重新发起'}, status=409)
        content_type = request.META.get('CONTENT_TYPE', '').split(';', 1)[0].strip().lower()
        body = request._request.body
        if content_type != 'application/sdp' or not body or len(body) > MAX_SDP_BYTES:
            return Response({'result': 'WebRTC SDP 请求无效'}, status=400)
        try:
            base, key, model = provider_config()
            if call.model_name and call.model_name != model:
                return Response({'result': '实时模型已更换，请重新发起通话'}, status=409)
            upstream = requests.post(f'{base}/api/v1/webrtc/realtime', params={'model': model},
                headers={'Authorization': f'Bearer {key}', 'Content-Type': 'application/sdp', 'Accept': 'application/sdp'},
                data=body, timeout=(5, 25), allow_redirects=False)
        except VoiceServiceError as error:
            return Response({'result': str(error), 'code': error.code}, status=503)
        except requests.Timeout:
            return Response({'result': '百炼实时语音建连超时，请重试', 'code': 'timeout'}, status=504)
        except requests.RequestException:
            logger.exception('Voice call SDP exchange failed call=%s', call.id)
            return Response({'result': '无法连接百炼实时语音服务，请检查服务器网络', 'code': 'connection'}, status=502)
        try:
            if upstream.status_code != 200:
                detail = safe_error_text(upstream.text, key)
                logger.warning('Voice call provider rejected SDP call=%s status=%s detail=%s', call.id, upstream.status_code, detail)
                return Response({'result': detail or f'实时语音服务拒绝建连（HTTP {upstream.status_code}）', 'code': 'provider_error'}, status=502)
            answer = upstream.text.strip()
        finally:
            upstream.close()
        if not answer.startswith('v=0'):
            return Response({'result': '实时语音服务未返回有效 SDP 应答', 'code': 'invalid_sdp'}, status=502)
        updated = VoiceCall.objects.filter(pk=call.id, status='connecting').update(status='active', connected_at=now())
        if not updated and not VoiceCall.objects.filter(pk=call.id, status='active').exists():
            return Response({'result': '通话已结束，请重新发起'}, status=409)
        response = HttpResponse(answer + '\r\n', content_type='application/sdp')
        response['Cache-Control'] = 'no-store'
        return response


class FriendVoiceCallTurnsView(APIView):
    permission_classes = (IsAuthenticated,)

    @transaction.atomic
    def post(self, request, call_id):
        call = get_object_or_404(VoiceCall.objects.select_for_update().select_related('friend__me__user'),
                                 pk=call_id, friend__me__user=request.user)
        if call.status not in ('connecting', 'active'):
            return Response({'result': '通话已结束，不能再添加记录'}, status=409)
        turns = request.data.get('turns')
        if not isinstance(turns, list) or len(turns) > 20:
            raise ValidationError({'result': '本次记录数量无效'})
        created = []
        for turn in turns:
            if not isinstance(turn, dict):
                raise ValidationError({'result': '通话记录格式无效'})
            sequence = turn.get('sequence')
            user_text = str(turn.get('user_text') or '').strip()
            assistant_text = str(turn.get('assistant_text') or '').strip()
            if type(sequence) is not int or not 1 <= sequence <= MAX_CALL_TURNS:
                raise ValidationError({'result': '通话轮次无效'})
            if not user_text or len(user_text) > 1000 or len(assistant_text) > 20000:
                raise ValidationError({'result': '通话转写文本为空或超出长度限制'})
            created_at_raw = turn.get('created_at')
            try:
                created_at = parse_datetime(created_at_raw) if isinstance(created_at_raw, str) and len(created_at_raw) <= 64 else None
            except ValueError:
                created_at = None
            received_at = now()
            if (not created_at or not is_aware(created_at)
                    or created_at < call.started_at - timedelta(seconds=30)
                    or created_at > received_at + timedelta(seconds=30)):
                # Older clients and clocks outside a reasonable range use the
                # trusted server receipt time instead.
                created_at = received_at
            elif created_at > received_at:
                # Tolerate a small client clock skew without placing a message
                # in the future or advancing the friend list into the future.
                created_at = received_at
            item, was_created = Message.objects.get_or_create(
                voice_call=call, voice_turn_index=sequence,
                defaults={'friend': call.friend, 'source': 'voice', 'user_message': user_text,
                          'output': assistant_text, 'input': json.dumps({'source': 'voice', 'call_id': call.id,
                                                                         'model': call.model_name}, ensure_ascii=False),
                          'create_time': created_at})
            if not was_created and (item.user_message != user_text or item.output != assistant_text):
                return Response({'result': '轮次编号已用于其他对话，请重新同步'}, status=409)
            if was_created:
                created.append(item.id)
        if created:
            latest_activity = max(item.create_time for item in Message.objects.filter(pk__in=created))
            Friend.objects.filter(pk=call.friend_id, update_time__lt=latest_activity).update(update_time=latest_activity)
        return Response({'result': 'success', 'saved': len(created), 'message_ids': created})


class FriendVoiceCallDetailView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request, call_id):
        call = get_object_or_404(VoiceCall.objects.select_related('friend__character'),
                                 pk=call_id, friend__me__user=request.user)
        return Response({'result': 'success', 'call': call_data(call, include_turns=True)})

    def delete(self, request, call_id):
        call = get_object_or_404(VoiceCall.objects.select_related('friend'),
                                 pk=call_id, friend__me__user=request.user)
        call.delete()  # The linked voice-source Message rows are deleted with the call.
        return Response({'result': 'success'})


class FriendVoiceCallEndView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request, call_id):
        call = get_object_or_404(VoiceCall.objects.select_related('friend__character', 'friend__me__user'),
                                 pk=call_id, friend__me__user=request.user)
        if call.status in ('ended', 'failed'):
            return Response({'result': 'success', 'call': call_data(call)})
        call.ended_at = now()
        call.duration_seconds = max(0, int((call.ended_at - call.started_at).total_seconds()))
        call.status = 'failed' if request.data.get('failed') is True else 'ended'
        call.performance = sanitized_metrics(request.data.get('performance'))
        call.save(update_fields=['ended_at', 'duration_seconds', 'status', 'performance'])
        messages = list(call.messages.order_by('voice_turn_index', 'id'))
        if messages:
            try:
                from web.views.friend.message.memory.update import update_memory
                update_memory(call.friend)
            except Exception:
                logger.exception('Voice call memory refresh failed call=%s friend=%s', call.id, call.friend_id)
            try:
                from web.services.ai_sse import collect_stream
                transcript = '\n'.join(f"用户：{item.user_message}\n好友：{item.output}" for item in messages)[-18000:]
                summary = collect_stream([
                    {'role': 'system', 'content': '请把一段 AI 好友实时语音通话整理成简短中文摘要。只列重要话题、用户明确表达的偏好或近况、双方约定；不要臆测，不要把闲聊细节都记下来，控制在 180 字内。'},
                    {'role': 'user', 'content': transcript},
                ], model=os.getenv('FRIEND_CALL_SUMMARY_MODEL', 'deepseek-chat'))
                call.transcript_summary = summary.strip()[:1000]
                call.save(update_fields=['transcript_summary'])
            except Exception:
                logger.exception('Voice call summary generation failed call=%s friend=%s', call.id, call.friend_id)
        return Response({'result': 'success', 'call': call_data(call)})
