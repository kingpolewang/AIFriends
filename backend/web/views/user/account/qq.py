import json
import re
from urllib.parse import parse_qsl

import requests

from web.models.qq import QQIdentity
from web.views.user.account.oauth import (
    REQUEST_TIMEOUT,
    OAuthBindingView,
    OAuthCallbackView,
    OAuthFlowError,
    OAuthIdentity,
    OAuthProvider,
    OAuthStartView,
    platform_avatar_url,
)


AUTHORIZATION_URL = 'https://graph.qq.com/oauth2.0/authorize'
TOKEN_URL = 'https://graph.qq.com/oauth2.0/token'
OPENID_URL = 'https://graph.qq.com/oauth2.0/me'
PROFILE_URL = 'https://graph.qq.com/user/get_user_info'


def _get_payload(endpoint, params, *, allow_form=False):
    response = requests.get(endpoint, params=params, timeout=REQUEST_TIMEOUT, allow_redirects=False)
    response.raise_for_status()
    if response.status_code != 200:
        raise OAuthFlowError('failed')
    body = response.text.strip()
    callback = re.fullmatch(r'callback\(\s*(\{.*\})\s*\)\s*;?', body, re.DOTALL)
    try:
        payload = json.loads(callback[1] if callback else body)
    except json.JSONDecodeError:
        if not allow_form or callback:
            raise OAuthFlowError('failed') from None
        fields = parse_qsl(body, strict_parsing=True, max_num_fields=16)
        payload = dict(fields)
        if len(fields) != len(payload):
            raise OAuthFlowError('failed')
    if not isinstance(payload, dict) or 'error' in payload:
        raise OAuthFlowError('failed')
    return payload


def _avatar_url(profile):
    for key in ('figureurl_qq_2', 'figureurl_qq_1'):
        avatar = platform_avatar_url(profile.get(key), 'qlogo.cn')
        if avatar:
            return avatar
    return ''


def _fetch_identity(app_id, app_key, redirect_uri, code):
    token_data = _get_payload(TOKEN_URL, {
        'grant_type': 'authorization_code', 'client_id': app_id, 'client_secret': app_key,
        'code': code, 'redirect_uri': redirect_uri, 'fmt': 'json',
    }, allow_form=True)
    token = token_data.get('access_token')
    if not isinstance(token, str) or not re.fullmatch(r'[\x21-\x7e]{1,4096}', token):
        raise OAuthFlowError('failed')

    claims = _get_payload(OPENID_URL, {'access_token': token, 'fmt': 'json'})
    openid = claims.get('openid')
    if str(claims.get('client_id')) != app_id or not isinstance(openid, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', openid):
        raise OAuthFlowError('failed')

    profile = _get_payload(PROFILE_URL, {'access_token': token, 'oauth_consumer_key': app_id, 'openid': openid})
    if str(profile.get('ret')) != '0':
        raise OAuthFlowError('failed')
    nickname = profile.get('nickname')
    return openid, nickname.strip()[:128] if isinstance(nickname, str) else '', _avatar_url(profile)


class QQProvider(OAuthProvider):
    key = 'qq'
    label = 'QQ'
    created_status = 'created'
    setting_names = ('QQ_APP_ID', 'QQ_APP_KEY', 'QQ_REDIRECT_URI')
    authorize_endpoint = AUTHORIZATION_URL
    scope = 'get_user_info'
    identity_model = QQIdentity

    def config(self):
        config = super().config()
        return config if config and re.fullmatch(r'[0-9]{1,32}', config[0]) else None

    def fetch_identity(self, app_id, app_key, redirect_uri, code):
        return OAuthIdentity(*_fetch_identity(app_id, app_key, redirect_uri, code))

    def identity_fields(self, app_id, subject):
        return {'app_id': app_id, 'openid': subject}


provider = QQProvider()


class QQStartView(OAuthStartView):
    provider = provider


class QQCallbackView(OAuthCallbackView):
    provider = provider


class QQBindingView(OAuthBindingView):
    provider = provider
