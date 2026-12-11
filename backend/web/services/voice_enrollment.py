"""CosyVoice enrollment transport; never expose credentials or sample audio."""
import logging
import os
import re
import uuid
from urllib.parse import urlsplit

import requests
from django.views.decorators.debug import sensitive_variables
from web.services.ai_sse import safe_error_text

logger = logging.getLogger(__name__)
DEFAULT_ENDPOINT = 'https://dashscope.aliyuncs.com/api/v1/services/audio/tts/customization'
TARGET_MODEL = 'cosyvoice-v3-flash'  # Match friend chat's synthesis model.
REALTIME_TARGET_MODEL = 'qwen3.8-omni-flash-realtime'
REALTIME_TARGET_MODELS = {REALTIME_TARGET_MODEL, 'qwen3.5-omni-plus-realtime', 'qwen3.5-omni-flash-realtime'}
SUPPORTED_TARGET_MODELS = {TARGET_MODEL, *REALTIME_TARGET_MODELS}


class VoiceServiceError(RuntimeError):
    def __init__(self, message, *, code='voice_service_error', upstream_status=None, request_id=''):
        super().__init__(message)
        self.code = code
        self.upstream_status = upstream_status
        self.request_id = request_id


def enrollment_prefix(value):
    """Display names may be Chinese; provider identifiers must be ASCII <=10."""
    value = str(value or '').strip()
    return value if re.fullmatch(r'[A-Za-z0-9]{1,10}', value) else 'v' + uuid.uuid4().hex[:9]


def _clean_detail(value, key):
    text = str(value or '')[:4000]
    text = re.sub(r'data:audio/[^\s,;]+;base64,[A-Za-z0-9+/=]*', '[音频已隐藏]', text)
    text = re.sub(r'https?://[^\s\"\'<>]+', '[链接已隐藏]', text)
    return safe_error_text(text, key)


def _request_id(value):
    return re.sub(r'[^A-Za-z0-9_.:-]', '', str(value or ''))[:100]


def realtime_model():
    return os.getenv('FRIEND_REALTIME_MODEL', REALTIME_TARGET_MODEL).strip()


def realtime_config():
    model = realtime_model()
    if model not in REALTIME_TARGET_MODELS:
        raise VoiceServiceError('实时模型未配置或不支持角色音色，请管理员检查 FRIEND_REALTIME_MODEL', code='configuration')
    base = os.getenv('FRIEND_REALTIME_API_BASE', '').strip()
    try:
        parts = urlsplit(base)
        if (parts.scheme != 'https' or not parts.hostname or parts.username or parts.password
                or parts.path not in ('', '/') or parts.query or parts.fragment or '<' in base):
            raise ValueError
    except ValueError:
        raise VoiceServiceError('请管理员配置有效的 FRIEND_REALTIME_API_BASE 业务空间 HTTPS 域名', code='configuration') from None
    key = (os.getenv('FRIEND_REALTIME_API_KEY') or os.getenv('DASHSCOPE_API_KEY') or os.getenv('ALI_KEY') or '').strip()
    if key.lower().startswith('bearer '):
        key = key[7:].strip()
    if not key or any(char.isspace() for char in key):
        raise VoiceServiceError('请管理员检查 FRIEND_REALTIME_API_KEY 实时语音密钥', code='configuration')
    return f'https://{parts.netloc}', key, model


def voice_catalog_item(voice, model):
    return {'id': voice.id, 'name': voice.name,
            'has_realtime_voice': bool(voice.realtime_voice_id and voice.realtime_voice_model == model),
            'realtime_voice_model': voice.realtime_voice_model}


def _service_error(payload, status, key, *, realtime=False):
    code = _clean_detail(payload.get('code') or f'HTTP_{status}', key)
    detail = _clean_detail(payload.get('message') or payload.get('error') or '', key)
    text = (code + ' ' + detail).lower()
    if status == 401 or any(item in text for item in ('invalidapikey', 'invalid_api_key', 'unauthorized')):
        setting = 'FRIEND_REALTIME_API_KEY' if realtime else 'ALI_KEY'
        message = f'语音服务鉴权失败，请管理员检查 {setting} 与业务空间是否匹配'
    elif any(item in text for item in ('insufficientbalance', 'arrearage', 'balance', 'quotaexceeded')):
        message = '语音服务余额不足或额度已用尽，请管理员检查账户'
    elif 'prefix' in text:
        message = '语音服务拒绝了音色编号，编号必须是最多10位英文字母或数字'
    elif any(item in text for item in ('download', 'inaccessible', 'fetch audio')):
        message = '语音服务无法读取参考音频，请检查接口是否支持 Base64 音频'
    elif any(item in text for item in ('too_short', 'tooshort', 'too short', 'audio duration', 'too_long', 'toolong')):
        message = '克隆片段中的有效人声不足，请调整片段起点，选择10至30秒清晰人声'
    elif any(item in text for item in ('audioformat', 'audio_format', 'audio format', 'decode', 'sample_rate')):
        message = '语音服务无法解码音频，请检查声音格式或重新录制'
    elif any(item in text for item in ('novalidaudio', 'no valid', 'silence', 'no speech')):
        message = '参考音频中没有足够的清晰人声，请重新录制10至20秒'
    elif status == 403 or any(item in text for item in ('permission', 'accessdenied', 'notallowed')):
        message = '语音服务未授权，请管理员检查模型权限、业务空间和接口地域'
    elif status == 404 or 'modelnotfound' in text:
        setting = 'FRIEND_REALTIME_API_BASE' if realtime else 'VOICE_URL'
        message = f'语音接口或目标模型不存在，请管理员核对 {setting} 和模型权限'
    elif status == 429:
        message = '语音服务调用频率受限，请稍后再试'
    elif status >= 500:
        message = '语音平台暂时异常，请稍后再试'
    else:
        message = '语音克隆请求参数不符合服务要求'
    request_id = _request_id(_clean_detail(payload.get('request_id'), key))
    suffix = f'（{code}）' + (f'：{detail}' if detail else '')
    logger.warning('Voice enrollment rejected status=%s code=%s request_id=%s', status, code, request_id)
    return VoiceServiceError(message + suffix, code=code, upstream_status=status, request_id=request_id)


@sensitive_variables()
def create_voice(audio, prefix, *, target_model=TARGET_MODEL):
    if target_model not in SUPPORTED_TARGET_MODELS:
        raise VoiceServiceError('当前模型不支持角色音色复刻', code='unsupported_target_model')
    realtime = target_model in REALTIME_TARGET_MODELS
    if realtime:
        base, api_key, model = realtime_config()
        if target_model != model:
            raise VoiceServiceError('实时模型已变更，请重试音色同步', code='configuration')
        endpoint = f'{base}/api/v1/services/audio/tts/customization'
    else:
        endpoint = (os.getenv('VOICE_URL') or DEFAULT_ENDPOINT).strip().strip('\"\'')
        api_key = (os.getenv('ALI_KEY') or os.getenv('DASHSCOPE_API_KEY') or '').strip().strip('\"\'')
    if api_key.lower().startswith('bearer '):
        api_key = api_key[7:].strip()
    if not api_key or any(char.isspace() for char in api_key):
        raise VoiceServiceError('语音克隆密钥未配置或格式无效，请管理员检查 ALI_KEY', code='configuration')
    try:
        parts = urlsplit(endpoint)
        if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username or parts.password:
            raise ValueError()
        if parts.path.rstrip('/').endswith('/chat/completions') or parts.hostname.endswith('.example') or '{' in endpoint:
            raise ValueError()
    except ValueError:
        raise VoiceServiceError('VOICE_URL 配置错误：应使用语音音色复刻接口 /api/v1/services/audio/tts/customization，不能使用聊天接口', code='configuration') from None
    if realtime:
        # Omni-Realtime uses a distinct enrollment payload from CosyVoice/Qwen-Audio.
        body = {'model': 'qwen-voice-enrollment',
                'parameters': {'voice_clone_mode': 'normal'},
                'input': {'action': 'create', 'target_model': target_model,
                          'preferred_name': enrollment_prefix(prefix),
                          'audio': {'data': audio}}}
    else:
        body = {'model': 'voice-enrollment', 'input': {
            'action': 'create_voice', 'target_model': target_model,
            'prefix': enrollment_prefix(prefix), 'audio': audio,
        }}
    response = None
    try:
        response = requests.post(endpoint, headers={'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'},
                                 json=body, timeout=(10, 150), allow_redirects=False)
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        if response.status_code != 200 or payload.get('code') not in (None, '', 0, '0', 200, '200', 'Success', 'success'):
            raise _service_error(payload, response.status_code, api_key, realtime=realtime)
        output = payload.get('output')
        voice_key = 'voice' if target_model in REALTIME_TARGET_MODELS else 'voice_id'
        if not isinstance(output, dict) or not isinstance(output.get(voice_key), str) or not output[voice_key].strip() or len(output[voice_key]) > 160:
            raise VoiceServiceError('语音服务没有返回有效音色编号，请管理员核对音色复刻接口', code='invalid_response', request_id=_request_id(_clean_detail(payload.get('request_id'), api_key)))
        return payload
    except requests.Timeout:
        raise VoiceServiceError('语音克隆服务响应超时，生成结果尚未确认，请联系管理员核对平台记录后再重试', code='timeout') from None
    except requests.exceptions.SSLError:
        setting = 'FRIEND_REALTIME_API_BASE' if realtime else 'VOICE_URL'
        raise VoiceServiceError(f'语音服务 TLS 证书校验失败，请管理员检查 {setting}', code='tls_error') from None
    except requests.RequestException:
        raise VoiceServiceError('服务器无法连接语音平台，请检查接口地址和服务器网络', code='connection_error') from None
    finally:
        if response is not None:
            response.close()
