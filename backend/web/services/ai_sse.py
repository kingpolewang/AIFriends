"""OpenAI-compatible SSE transport with paired credentials and safe diagnostics."""
import json
import os
import re
from typing import Iterable, Tuple
from urllib.parse import urlsplit, urlunsplit

import requests


class AIServiceError(Exception):
    def __init__(self, message, code='upstream_error', status=None):
        super().__init__(message)
        self.code = code
        self.status = status


def normalize_api_key(value):
    value = str(value or '').strip()
    if value[:7].lower() == 'bearer ':
        value = value[7:].strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in '\"\'':
        value = value[1:-1].strip()
    if any(char.isspace() for char in value):
        raise AIServiceError('API Key 含有空格或换行，请只填写密钥本身', 'configuration')
    return value


def completion_url(base):
    base = str(base or '').strip().strip('\"\'')
    try:
        parts = urlsplit(base)
        if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username or parts.password:
            raise ValueError()
        path = parts.path.rstrip('/')
        if not path.endswith('/chat/completions'):
            path += '/chat/completions'
        return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ''))
    except ValueError:
        raise AIServiceError('API 地址无效，请填写 http(s) 地址或完整的 /v1/chat/completions 地址', 'configuration') from None


def resolve_credentials(api_base=None, api_key=None, use_system_api=True):
    custom_base = str(api_base or '').strip()
    custom_key = normalize_api_key(api_key)
    if custom_base or custom_key or not use_system_api:
        if not custom_base or not custom_key:
            raise AIServiceError('自定义 API 地址和 API Key 必须同时填写；不会混用系统密钥', 'configuration')
        return completion_url(custom_base), custom_key, 'custom'
    base = os.getenv('API_BASE', '').strip()
    key = normalize_api_key(os.getenv('API_KEY', ''))
    if not base or not key:
        raise AIServiceError('系统 API_BASE/API_KEY 未配置，请联系管理员', 'configuration')
    return completion_url(base), key, 'system'


def safe_error_text(value, *secrets):
    text = str(value or '')
    for secret in secrets:
        if secret:
            text = text.replace(str(secret), '[已隐藏密钥]')
    text = re.sub(r'(?i)\bBearer\s+[^\s,;\"\']+', 'Bearer [已隐藏密钥]', text)
    text = re.sub(r'(?i)\bsk-[a-z0-9_-]+', '[已隐藏密钥]', text)
    return ' '.join(text.split())[:240]


def _provider_message(payload, key):
    if not isinstance(payload, dict):
        return ''
    error = payload.get('error')
    value = error.get('message') or error.get('code') if isinstance(error, dict) else error
    return safe_error_text(value or payload.get('message') or payload.get('detail'), key)


def _http_error(response, key):
    detail = ''
    try:
        body = bytearray()
        for chunk in response.iter_content(chunk_size=2048):
            body.extend(chunk)
            if len(body) >= 4096:
                break
        detail = _provider_message(json.loads(body[:4096].decode('utf-8')), key)
    except (ValueError, UnicodeError, requests.RequestException):
        pass
    status = response.status_code
    messages = {
        400: 'API 拒绝了请求，请检查模型名称和请求参数',
        401: 'API Key 无效、过期或与该平台不匹配',
        403: 'API 拒绝访问，请检查账号和模型授权',
        404: 'API 路径或模型不存在，请核对完整接口地址和模型 ID',
        429: 'API 请求受限，请检查调用频率、余额和额度',
    }
    message = messages.get(status, 'API 平台服务异常' if status >= 500 else 'API 调用失败')
    return AIServiceError(f'{message}（HTTP {status}）' + (f'：{detail}' if detail else ''), 'http_error', status)


def stream_chat_completion(messages: list[dict], model='deepseek-chat', temperature=None,
                           api_base=None, api_key=None, use_system_api=True,
                           timeout=(15, 180)) -> Tuple[Iterable[str], requests.Response]:
    endpoint, key, _ = resolve_credentials(api_base, api_key, use_system_api)
    model = str(model or '').strip()
    if not model:
        raise AIServiceError('请填写 API 平台中的真实模型 ID', 'configuration')
    body = {'model': model, 'messages': messages, 'stream': True}
    # Avoid imposing provider-specific optional parameters such as stream_options.
    if temperature is not None:
        body['temperature'] = temperature
    try:
        response = requests.post(endpoint, headers={'Authorization': f'Bearer {key}',
            'Content-Type': 'application/json', 'Accept': 'text/event-stream'},
            json=body, stream=True, timeout=timeout)
    except requests.Timeout:
        raise AIServiceError('连接 API 超时，请检查服务状态或稍后重试', 'timeout') from None
    except requests.exceptions.SSLError:
        raise AIServiceError('API 的 TLS 证书校验失败，请核对接口地址与服务证书', 'connection') from None
    except requests.RequestException:
        raise AIServiceError('无法连接 API，请检查地址、DNS 和服务器网络', 'connection') from None
    if response.status_code >= 400:
        try:
            raise _http_error(response, key)
        finally:
            response.close()

    def deltas():
        received = False

        def frame(data, event):
            nonlocal received
            if data.strip() == '[DONE]':
                return True
            try:
                payload = json.loads(data)
            except (ValueError, TypeError):
                raise AIServiceError('API 返回了无法解析的 SSE 数据，请检查接口协议', 'invalid_stream') from None
            if not isinstance(payload, dict):
                raise AIServiceError('API 流式数据格式不正确', 'invalid_stream')
            if payload.get('error') or event == 'error':
                detail = _provider_message(payload, key)
                raise AIServiceError('API 流式调用失败' + (f'：{detail}' if detail else ''), 'upstream_error')
            choices = payload.get('choices') or []
            if choices:
                choice = choices[0]
                content = (choice.get('delta') or {}).get('content')
                if isinstance(content, list):
                    content = ''.join(str(part.get('text') or '') for part in content if isinstance(part, dict))
                if isinstance(content, str) and content:
                    received = True
                    yield content
                elif choice.get('message'):
                    raise AIServiceError('API 返回了普通 JSON，未返回 SSE；请确认该模型支持 stream=true', 'invalid_stream')
            return False

        pending, event = [], ''
        try:
            # Decode SSE explicitly as UTF-8; requests may otherwise assume Latin-1.
            for raw in response.iter_lines(chunk_size=1, decode_unicode=False):
                line = raw.decode('utf-8-sig') if isinstance(raw, bytes) else raw
                if not line:
                    if pending:
                        done = yield from frame('\n'.join(pending), event)
                        pending, event = [], ''
                        if done:
                            break
                    else:
                        event = ''
                    continue
                if line.startswith(':') or line.startswith(('id:', 'retry:')):
                    continue
                if line.startswith('event:'):
                    event = line[6:].strip()
                    continue
                if line.startswith('data:'):
                    # Tolerate gateways that omit blank separators between chunks.
                    if pending:
                        try:
                            json.loads('\n'.join(pending))
                        except ValueError:
                            pass
                        else:
                            done = yield from frame('\n'.join(pending), event)
                            pending = []
                            if done:
                                break
                    pending.append(line[5:].lstrip(' '))
                    if sum(map(len, pending)) > 1024 * 1024:
                        raise AIServiceError('API 流式分片过大或格式异常', 'invalid_stream')
                elif line.strip():
                    try:
                        payload = json.loads(line)
                    except ValueError:
                        payload = {}
                    detail = _provider_message(payload, key)
                    raise AIServiceError(detail or 'API 未返回 SSE 数据，请核对模型和接口的流式支持', 'invalid_stream')
            if pending:
                yield from frame('\n'.join(pending), event)
            if not received:
                raise AIServiceError('模型没有返回回复正文，请检查模型 ID、额度和流式支持', 'empty_response')
        except requests.RequestException:
            raise AIServiceError('API 流式连接中断，请稍后重试', 'stream_interrupted') from None
        except UnicodeError:
            raise AIServiceError('API 流式输出不是有效的 UTF-8 文本', 'invalid_stream') from None
        finally:
            response.close()

    return deltas(), response


def collect_stream(messages, model='deepseek-chat', temperature=None):
    iterator, response = stream_chat_completion(messages, model, temperature)
    try:
        return ''.join(iterator)
    finally:
        response.close()
