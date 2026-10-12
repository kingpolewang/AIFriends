"""OpenAI-compatible SSE client used by all text conversations.

The endpoint and key are read only from backend/.env (API_BASE/API_KEY).
"""
import json
import os
from typing import Iterable, Tuple

import requests


def completion_url(base: str) -> str:
    base = (base or '').strip().rstrip('/')
    return base if base.endswith('/chat/completions') else f'{base}/chat/completions'


def stream_chat_completion(messages: list[dict], model: str = 'deepseek-chat', temperature: float = 0.7,
                           api_base: str | None = None, api_key: str | None = None,
                           use_system_api: bool = True,
                           timeout: tuple[int, int] = (15, 180)) -> Tuple[Iterable[str], requests.Response]:
    """Return an iterator of content deltas and the open response.

    ``stream=True`` is deliberately used here instead of a buffered completion.
    The caller owns the response and should close it after consuming the iterator.
    """
    # A participant's credentials are preferred whenever they are present.
    # ``use_system_api`` remains useful as the default when no custom value was
    # supplied, but it must not silently discard a configured custom endpoint
    # or key (the room editor keeps the saved key hidden on subsequent edits).
    custom_key = (api_key or '').strip()
    custom_base = (api_base or '').strip()
    key = custom_key or os.getenv('API_KEY', '')
    base = custom_base or os.getenv('API_BASE', '')
    if not key or not base:
        raise RuntimeError('API_KEY/API_BASE 未配置')
    response = requests.post(
        completion_url(base),
        headers={'Authorization': f'Bearer {key}', 'Content-Type': 'application/json', 'Accept': 'text/event-stream'},
        json={'model': model, 'messages': messages, 'temperature': temperature, 'stream': True,
              'stream_options': {'include_usage': True}},
        stream=True,
        timeout=timeout,
    )
    response.raise_for_status()

    def deltas():
        # DeepSeek sends short SSE frames; chunk_size=1 prevents requests from
        # buffering several frames and makes each token reach the browser promptly.
        for raw in response.iter_lines(chunk_size=1, decode_unicode=True):
            if not raw:
                continue
            if isinstance(raw, bytes):
                raw = raw.decode('utf-8', errors='ignore')
            line = raw.strip()
            if line.startswith('data:'):
                line = line[5:].strip()
            if line == '[DONE]':
                break
            try:
                payload = json.loads(line)
            except (TypeError, ValueError):
                continue
            choices = payload.get('choices') or []
            if choices:
                delta = choices[0].get('delta') or {}
                content = delta.get('content')
                if content:
                    yield str(content)

    return deltas(), response


def collect_stream(messages: list[dict], model: str = 'deepseek-chat', temperature: float = 0.7) -> str:
    iterator, response = stream_chat_completion(messages, model, temperature)
    try:
        return ''.join(iterator)
    finally:
        response.close()
