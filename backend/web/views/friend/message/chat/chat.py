import asyncio
import base64
import json
import logging
import threading

from django.http import StreamingHttpResponse
from django.utils.timezone import now
from langchain_core.messages import HumanMessage, BaseMessageChunk, AIMessage, SystemMessage
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import BaseRenderer
from rest_framework.response import Response
from rest_framework.views import APIView
from queue import Empty, Queue

from web.models.friend import Friend, Message, SystemPrompt
from web.services.friend_speech import cosyvoice_task, receive_audio, send_event

logger = logging.getLogger(__name__)


def build_chat_graph():
    # Vector-store initialization is only needed for an actual chat request.
    from web.views.friend.message.chat.graph import ChatGraph
    return ChatGraph.create_app()


def update_memory(friend):
    from web.views.friend.message.memory.update import update_memory as update
    return update(friend)


# 定义一个伪渲染器，防止 DRF 报错
class SSERenderer(BaseRenderer):
    media_type = 'text/event-stream'
    format = 'txt'
    def render(self, data, accepted_media_type=None, renderer_context=None):
        return json.dumps(data, ensure_ascii=False).encode('utf-8')

# 添加系统提示词
def add_system_prompt(state,friend):
    msgs=state['messages']
    system_prompts=SystemPrompt.objects.filter(title='回复').order_by('order_number')
    prompt=''
    for sp in system_prompts:
        prompt+=sp.prompt
    prompt += f"\n[角色性格]\n{friend.character.profile}\n"
    prompt += f"【长期记忆】\n{friend.memory}\n"
    prompt += f"[ai的姓名]\n{friend.character.name}\n"
    return {
        'messages': [SystemMessage(prompt)]+msgs,
    }
# 添加最近的消息
def add_recent_message(state,friend):
    msgs=state['messages']
    message_raw=list(Message.objects.filter(friend=friend).order_by('-create_time', '-id')[:20])
    message_raw.reverse()
    messages=[]
    for m in message_raw:
        # LangChain 库的代码，用于创建一个人类消息
        # HumanMessage 是 LangChain 中的一个消息类型，用于表示用户/人类发送的消息
        messages.append(HumanMessage(m.user_message))
        messages.append(AIMessage(m.output))
    return {
        'messages': msgs[:1]+messages+msgs[-1:],
    }
class MessageChatView(APIView):
    permission_classes = (IsAuthenticated,)
    renderer_classes = (SSERenderer,)
    def post(self, request):
        try:
            friend_id = int(request.data.get('friend_id'))
        except (TypeError, ValueError):
            return Response({'result': '请选择有效好友'}, status=400)
        message = str(request.data.get('message') or '').strip()
        if not message:
            return Response({'result': '消息不能为空'}, status=400)
        if len(message) > 1000:
            return Response({'result': '消息最多 1000 个字符'}, status=400)
        friends = Friend.objects.filter(id=friend_id,me__user=request.user)
        if not friends.exists():
            return Response({
                'result':'好友不存在'
            }, status=404)
        friend = friends.first()
        message_created_at = now()
        app = build_chat_graph()
        inputs={
            'messages':[HumanMessage(content=message)],
        }
        inputs=add_system_prompt(inputs,friend)
        inputs=add_recent_message(inputs,friend)
        # pprint(inputs)
        # 处理流式消息事件的生成器函数，主要作用是将AI模型的流式输出转换为Server-Sent Events (SSE) 格式
        # yield是Python的生层器

        # for data in event_stream():
        #     print(data)

        # 创建流式HTTP响应
        # StreamingHttpResponse是Django的特殊响应类，用于流式传输数据
        # event_stream()是生成器函数，会持续产生数据并推送给客户端
        response = StreamingHttpResponse(
            self.event_stream(app, inputs, friend, message,
                              request.data.get('voice_enabled', True) is not False,
                              message_created_at=message_created_at),
            content_type='text/event-stream'
        )
        # 设置缓存控制头，禁用缓存
        # 确保客户端不会缓存SSE数据，实现真正的实时推送
        response['Cache-Control'] = 'no-cache'

        #避免Nginx缓存
        response['X-Accel-Buffering'] = 'no'
        # 返回流式响应
        # 连接将保持打开状态，持续推送数据直到event_stream()结束
        return response

    async def tts_sender(self, app, inputs, mq, ws, task_id, cancelled=None):
        # 从app.stream获取消息和元数据，stream_mode="messages"表示以消息块形式返回
        for msg, metadata in app.stream(inputs, stream_mode="messages"):
            if cancelled is not None and cancelled.is_set():
                await ws.close()
                return
            # 检查消息是否为BaseMessageChunk类型（消息块）
            if isinstance(msg, BaseMessageChunk):
                # 如果消息包含实际内容，将其包装为SSE格式
                if isinstance(msg.content, str) and msg.content:
                    await send_event(ws, task_id, 'continue-task', {'input': {'text': msg.content}})
                    mq.put_nowait({'content': msg.content})
                #判断msg对象是否有'usage_metadata'这个属性
                if hasattr(msg, 'usage_metadata') and msg.usage_metadata:
                    mq.put_nowait({'usage':msg.usage_metadata})  # 持续更新，最终保留最后一条统计
        await send_event(ws, task_id, 'finish-task', {'input': {}})

    async def tts_receiver(self, mq, ws):
        async for chunk in receive_audio(ws):
            mq.put_nowait({'audio': base64.b64encode(chunk).decode('ascii')})

    async def run_tts_tasks(self,app,inputs,mq,voice_id,cancelled=None):
        async with cosyvoice_task(voice_id) as (ws, task_id):
            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(self.tts_sender(app, inputs, mq, ws, task_id, cancelled))
                tasks.create_task(self.tts_receiver(mq, ws))
    def work(self,app,inputs,mq,voice_id,cancelled=None):
        asyncio.run(self.run_tts_tasks(app,inputs,mq,voice_id,cancelled))

    def event_stream(self, app, inputs, friend, message, voice_enabled=True, message_created_at=None):
        cancelled = threading.Event()

        class ReplyQueue(Queue):
            def put_nowait(self, item):
                if not cancelled.is_set():
                    if isinstance(item, dict) and item.get('content'):
                        content_started.set()
                    super().put_nowait(item)

        mq = ReplyQueue()
        content_started = threading.Event()
        producer_completed = threading.Event()

        def produce():
            try:
                character_voice = friend.character.voice
                voice_id = character_voice.voice_id if character_voice else ''
                if voice_enabled and voice_id:
                    self.work(app, inputs, mq, voice_id, cancelled)
                else:
                    if voice_enabled:
                        mq.put_nowait({'voice_warning': '当前好友没有可用音色，已切换为文字回复', 'voice_unavailable': True})
                    for chunk, metadata in app.stream(inputs, stream_mode='messages'):
                        if cancelled.is_set():
                            break
                        if isinstance(chunk, BaseMessageChunk):
                            if isinstance(chunk.content, str) and chunk.content:
                                mq.put_nowait({'content': chunk.content})
                            if getattr(chunk, 'usage_metadata', None):
                                mq.put_nowait({'usage': chunk.usage_metadata})
                if not cancelled.is_set():
                    producer_completed.set()
            except Exception:
                logger.exception('Friend chat generation failed friend=%s', friend.id)
                # If TTS failed before any text reached the client, retry the
                # same request as a text stream. Once text has started, do not
                # replay the model response and risk duplicate content.
                if voice_enabled and not content_started.is_set() and not cancelled.is_set():
                    mq.put_nowait({'voice_warning': '语音服务暂不可用，已切换为文字回复', 'voice_unavailable': False})
                    try:
                        for chunk, metadata in app.stream(inputs, stream_mode='messages'):
                            if cancelled.is_set():
                                break
                            if isinstance(chunk, BaseMessageChunk):
                                if isinstance(chunk.content, str) and chunk.content:
                                    mq.put_nowait({'content': chunk.content})
                                if getattr(chunk, 'usage_metadata', None):
                                    mq.put_nowait({'usage': chunk.usage_metadata})
                        if not cancelled.is_set():
                            producer_completed.set()
                    except Exception:
                        logger.exception('Friend text fallback failed friend=%s', friend.id)
                        mq.put_nowait({'error': '语音与文字回复均未能完成，请稍后重试'})
                else:
                    mq.put_nowait({'error': '生成回复失败，请稍后重试'})
            finally:
                mq.put_nowait(None)

        threading.Thread(target=produce, name='friend-reply', daemon=True).start()
        full_output, full_usage = '', {}
        saved_id = None
        completed = False
        try:
            yield ': friend stream connected\n\n'
            while True:
                try:
                    msg = mq.get(timeout=2)
                except Empty:
                    yield ': friend heartbeat\n\n'
                    continue
                if msg is None:
                    completed = producer_completed.is_set()
                    break
                if msg.get('content'):
                    full_output += msg['content']
                    yield f"data: {json.dumps({'content': msg['content']}, ensure_ascii=False)}\n\n"
                if msg.get('audio'):
                    yield f"data: {json.dumps({'audio': msg['audio']})}\n\n"
                if msg.get('voice_warning'):
                    yield f"data: {json.dumps({'voice_warning': msg['voice_warning'], 'voice_unavailable': bool(msg.get('voice_unavailable'))}, ensure_ascii=False)}\n\n"
                if msg.get('error'):
                    yield f"data: {json.dumps({'error': msg['error']}, ensure_ascii=False)}\n\n"
                if msg.get('usage'):
                    full_usage = msg['usage']
        finally:
            cancelled.set()
            if full_output.strip():
                activity_time = message_created_at or now()
                saved = Message.objects.create(
                    friend=friend, user_message=message[:1000],
                    input=json.dumps([m.model_dump() for m in inputs['messages']], ensure_ascii=False)[:20000],
                    output=full_output[:20000], input_tokens=full_usage.get('input_tokens', 0),
                    output_tokens=full_usage.get('output_tokens', 0), total_tokens=full_usage.get('total_tokens', 0),
                    create_time=activity_time,
                )
                saved_id = saved.pk
                Friend.objects.filter(pk=friend.id, update_time__lt=activity_time).update(update_time=activity_time)
                if completed and Message.objects.filter(friend=friend).count() % 5 == 0:
                    try:
                        update_memory(friend)
                    except Exception:
                        logger.exception('Friend memory update failed friend=%s', friend.id)
        # Save before acknowledging completion, including partial replies on disconnect.
        if saved_id is not None:
            yield f"data: {json.dumps({'message_id': saved_id})}\n\n"
        yield 'data: [DONE]\n\n'
