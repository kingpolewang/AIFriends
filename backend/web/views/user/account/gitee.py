import re

import requests

from web.models.gitee import GiteeIdentity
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


AUTHORIZATION_URL = 'https://gitee.com/oauth/authorize'
TOKEN_URL = 'https://gitee.com/oauth/token'
PROFILE_URL = 'https://gitee.com/api/v5/user'


def _fetch_identity(client_id, client_secret, redirect_uri, code):
    token_response = requests.post(TOKEN_URL, data={
        'grant_type': 'authorization_code', 'code': code, 'client_id': client_id,
        'client_secret': client_secret, 'redirect_uri': redirect_uri,
    }, headers={'Accept': 'application/json'}, timeout=REQUEST_TIMEOUT, allow_redirects=False)
    token_response.raise_for_status()
    token_data = token_response.json()
    token = token_data.get('access_token') if isinstance(token_data, dict) else None
    if not isinstance(token, str) or not re.fullmatch(r'[\x21-\x7e]{1,4096}', token):
        raise OAuthFlowError('failed')

    identity_response = requests.get(PROFILE_URL, headers={
        'Authorization': f'Bearer {token}', 'Accept': 'application/json',
    }, timeout=REQUEST_TIMEOUT, allow_redirects=False)
    identity_response.raise_for_status()
    identity = identity_response.json()
    if not isinstance(identity, dict):
        raise OAuthFlowError('failed')
    gitee_id = identity.get('id')
    if isinstance(gitee_id, str) and re.fullmatch(r'[0-9]{1,19}', gitee_id):
        gitee_id = int(gitee_id)
    if type(gitee_id) is not int or not 1 <= gitee_id <= (1 << 63) - 1:
        raise OAuthFlowError('failed')
    login = identity.get('login')
    avatar = platform_avatar_url(identity.get('avatar_url'), 'gitee.com')
    return gitee_id, login.strip()[:128] if isinstance(login, str) else '', avatar


class GiteeProvider(OAuthProvider):
    key = 'gitee'
    label = 'Gitee'
    setting_names = ('GITEE_CLIENT_ID', 'GITEE_CLIENT_SECRET', 'GITEE_REDIRECT_URI')
    authorize_endpoint = AUTHORIZATION_URL
    scope = 'user_info'
    identity_model = GiteeIdentity

    def fetch_identity(self, client_id, client_secret, redirect_uri, code):
        return OAuthIdentity(*_fetch_identity(client_id, client_secret, redirect_uri, code))

    def identity_fields(self, client_id, subject):
        return {'gitee_id': subject}


provider = GiteeProvider()


def _oauth_settings():
    return provider.config()


class GiteeStartView(OAuthStartView):
    provider = provider


class GiteeCallbackView(OAuthCallbackView):
    provider = provider


class GiteeBindingView(OAuthBindingView):
    provider = provider
