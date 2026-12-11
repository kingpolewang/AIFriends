import asyncio
import json
import os
import uuid
from contextlib import asynccontextmanager

import websockets


class FriendSpeechError(RuntimeError):
    pass


async def send_event(socket, task_id, action, payload):
    await socket.send(json.dumps({
        'header': {'action': action, 'task_id': task_id, 'streaming': 'duplex'},
        'payload': payload,
    }, ensure_ascii=False))


def event_name(message):
    event = json.loads(message)['header']['event']
    if event == 'task-failed':
        raise FriendSpeechError('语音合成服务拒绝了本次请求，请检查好友音色')
    return event


@asynccontextmanager
async def cosyvoice_task(voice_id):
    api_key = os.getenv('ALI_KEY', '').strip()
    url = os.getenv('WSS_URL', '').strip()
    if not api_key or not url:
        raise FriendSpeechError('语音合成服务尚未配置')
    task_id = uuid.uuid4().hex
    async with websockets.connect(url, additional_headers={'Authorization': f'Bearer {api_key}'},
                                  open_timeout=8, close_timeout=2) as socket:
        await send_event(socket, task_id, 'run-task', {
            'task_group': 'audio',
            'task': 'tts',
            'function': 'SpeechSynthesizer',
            'model': 'cosyvoice-v3-flash',
            'parameters': {
                'text_type': 'PlainText', 'voice': voice_id, 'format': 'mp3',
                'sample_rate': 22050, 'volume': 50, 'rate': 1.25, 'pitch': 1,
            },
            'input': {},
        })
        async with asyncio.timeout(12):
            while event_name(await socket.recv()) != 'task-started':
                pass
        yield socket, task_id


async def receive_audio(socket):
    while True:
        message = await asyncio.wait_for(socket.recv(), timeout=30)
        if isinstance(message, bytes):
            yield message
        elif event_name(message) == 'task-finished':
            return


async def synthesize_friend_reply(text, voice_id):
    audio = bytearray()
    async with asyncio.timeout(65):
        async with cosyvoice_task(voice_id) as (socket, task_id):
            # The stored reply is capped below the provider limit per event.
            await send_event(socket, task_id, 'continue-task', {'input': {'text': text}})
            await send_event(socket, task_id, 'finish-task', {'input': {}})
            async for chunk in receive_audio(socket):
                audio.extend(chunk)
                if len(audio) > 12 * 1024 * 1024:
                    raise FriendSpeechError('这条回复的朗读音频过长')
    if not audio:
        raise FriendSpeechError('语音服务没有返回可播放的音频')
    return bytes(audio)
