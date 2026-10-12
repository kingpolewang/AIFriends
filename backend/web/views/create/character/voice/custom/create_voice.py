import os

import requests


class VoiceServiceError(RuntimeError):
    """Raised when the remote voice enrollment service cannot be reached."""


def create_voice(voice_url, prefix):
    endpoint = (os.getenv('VOICE_URL') or '').strip()
    api_key = (os.getenv('ALI_KEY') or '').strip()
    if not endpoint or not api_key:
        raise VoiceServiceError('语音克隆服务未配置')

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    data = {
        "model": "voice-enrollment",
        "input": {
            "action": "create_voice",
            "target_model": "cosyvoice-v3-flash",
            "prefix": prefix,
            "url": voice_url,
        }
    }
    try:
        response = requests.post(endpoint, headers=headers, json=data, timeout=(10, 180))
        payload = response.json()
    except requests.RequestException as exc:
        raise VoiceServiceError('语音克隆服务暂时无法连接') from exc
    except ValueError as exc:
        raise VoiceServiceError('语音克隆服务返回了无效结果') from exc

    if response.status_code >= 400:
        raise VoiceServiceError('语音克隆服务拒绝了本次请求')
    if not isinstance(payload, dict):
        raise VoiceServiceError('语音克隆服务返回了无效结果')
    return payload
