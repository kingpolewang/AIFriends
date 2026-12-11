import hashlib
import logging
import re
import secrets
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import unquote, urlencode, urlsplit, urlunsplit

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import DatabaseError, IntegrityError, transaction
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.timezone import now
from django.views import View
from django.views.decorators.cache import never_cache
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken

from web.models.gitee import GiteeOAuthAttempt
from web.models.user import UserProfile


LOGIN_PATH = '/user/account/login/'
PROFILE_PATH = '/user/profile/'
STATE_TTL = timedelta(minutes=10)
REQUEST_TIMEOUT = (4, 8)
logger = logging.getLogger(__name__)


class OAuthFlowError(Exception):
    pass


@dataclass(frozen=True)
class OAuthIdentity:
    subject: str | int
    login: str
    avatar_url: str = ''


def platform_avatar_url(value, domain):
    if not isinstance(value, str) or len(value) > 2048 or '\\' in value:
        return ''
    if any(ord(char) < 33 or ord(char) == 127 for char in value):
        return ''
    try:
        url = urlsplit(value)
        port = url.port
    except ValueError:
        return ''
    host = url.hostname or ''
    if url.scheme not in ('http', 'https') or port not in (None, 443 if url.scheme == 'https' else 80):
        return ''
    if not (host == domain or host.endswith('.' + domain)) or url.username is not None or url.password is not None:
        return ''
    return urlunsplit(('https', host, url.path, url.query, ''))


class OAuthProvider:
    created_status = 'success'

    def config(self):
        client_id, secret, redirect_uri = (getattr(settings, name, '') for name in self.setting_names)
        if not all((client_id, secret, redirect_uri)):
            return None
        try:
            callback = urlsplit(redirect_uri)
            port = callback.port
        except ValueError:
            return None
        if (not callback.hostname or callback.username or callback.password or callback.query or callback.fragment
                or callback.path != reverse(f'{self.key}-oauth-callback') or port == 0):
            return None
        if callback.scheme != 'https' and not (
            callback.scheme == 'http' and callback.hostname in ('localhost', '127.0.0.1', '::1')
        ):
            return None
        return client_id, secret, redirect_uri

    def browser_cookie_name(self, config):
        name = f'{self.key}_oauth_browser'
        return name if config and config[2].startswith('http://') else f'__Host-{name}'

    def authorization_url(self, config, state):
        query = urlencode({
            'client_id': config[0], 'redirect_uri': config[2], 'response_type': 'code',
            'scope': self.scope, 'state': state,
        })
        return f'{self.authorize_endpoint}?{query}'


def _safe_destination(value):
    if not value or len(value) > 1024:
        return '/'
    decoded = unquote(value)
    if any(ord(char) < 32 or ord(char) == 127 for char in decoded) or '\\' in decoded:
        return '/'
    if not value.startswith('/') or value.startswith('//') or decoded.startswith('//'):
        return '/'
    if not url_has_allowed_host_and_scheme(value, allowed_hosts=set()):
        return '/'
    path = urlsplit(value).path.rstrip('/')
    if path == LOGIN_PATH.rstrip('/') or path == '/api' or path.startswith('/api/'):
        return '/'
    return value


def _digest(value):
    return hashlib.sha256(value.encode('ascii')).hexdigest()


def _begin_attempt(provider, config, destination='/', user=None):
    state = secrets.token_urlsafe(32)
    browser = ('b' if user else 'l') + secrets.token_urlsafe(32)
    started_at = now()
    GiteeOAuthAttempt.objects.filter(expires_at__lte=started_at).delete()
    GiteeOAuthAttempt.objects.create(
        provider=provider.key, state_digest=_digest(state), browser_digest=_digest(browser), user=user,
        redirect_path=destination, expires_at=started_at + STATE_TTL,
    )
    return provider.authorization_url(config, state), browser


def _set_browser_cookie(response, name, browser):
    response.set_cookie(name, browser, max_age=int(STATE_TTL.total_seconds()),
                        secure=name.startswith('__Host-'), httponly=True, samesite='Lax')
    return response


def _claim_attempt(provider, state, browser):
    if not re.fullmatch(r'[A-Za-z0-9_-]{43}', state) or not re.fullmatch(r'[bl][A-Za-z0-9_-]{43}', browser):
        return None
    checked_at = now()
    available = GiteeOAuthAttempt.objects.filter(
        provider=provider.key, state_digest=_digest(state), browser_digest=_digest(browser),
        expires_at__gt=checked_at, used_at__isnull=True,
    )
    attempt = available.first()
    # Only the worker that claims the unused row may exchange the code.
    if attempt is None or not available.update(used_at=checked_at):
        return None
    return attempt


def _finish(provider, status, *, destination='/', binding=False, cookie_to_clear=None):
    target = PROFILE_PATH if binding else LOGIN_PATH
    query = {provider.key: status}
    if not binding and destination != '/':
        query['redirect'] = destination
    response = HttpResponseRedirect(f'{target}?{urlencode(query)}')
    response['Referrer-Policy'] = 'no-referrer'
    if cookie_to_clear:
        response.delete_cookie(cookie_to_clear, samesite='Lax')
    return response


def _sign_in(provider, identity_fields, account):
    user_model = get_user_model()
    handle = re.sub(r'[^A-Za-z0-9_.-]', '_', account.login).strip('_.-')[:64]
    base_name = f'{provider.key}_{handle}' if handle else provider.key
    for attempt in range(5):
        username = base_name if attempt == 0 and handle else f'{base_name}_{secrets.token_hex(8)}'
        try:
            with transaction.atomic():
                identity = provider.identity_model.objects.select_related('user').filter(**identity_fields).first()
                if identity is not None:
                    if not identity.user.is_active:
                        raise OAuthFlowError('failed')
                    if identity.login != account.login:
                        provider.identity_model.objects.filter(pk=identity.pk).update(login=account.login)
                    if account.avatar_url:
                        profile, _ = UserProfile.objects.get_or_create(user=identity.user)
                        default_photo = UserProfile._meta.get_field('photo').get_default()
                        # Match the default in the write query so a concurrent profile edit wins.
                        UserProfile.objects.filter(pk=profile.pk, photo__in=('', default_photo)).update(photo=account.avatar_url)
                    return identity.user, False

                user = user_model.objects.create_user(username=username)
                if account.avatar_url:
                    UserProfile.objects.create(user=user, photo=account.avatar_url)
                else:
                    UserProfile.objects.create(user=user)
                provider.identity_model.objects.create(user=user, login=account.login, **identity_fields)
                return user, True
        except IntegrityError:
            # The user's insert rolls back when a concurrent callback wins the identity constraint.
            continue
    raise OAuthFlowError('failed')


def _refresh_belongs_to(request, user_id):
    token = request.COOKIES.get('refresh_token')
    if not token:
        return False
    try:
        return str(RefreshToken(token).get(api_settings.USER_ID_CLAIM)) == str(user_id)
    except TokenError:
        return False


def _bind_identity(provider, user_id, identity_fields, login):
    try:
        with transaction.atomic():
            user = get_user_model().objects.select_for_update().filter(pk=user_id, is_active=True).first()
            if user is None:
                raise OAuthFlowError('expired')
            identity = provider.identity_model.objects.filter(user=user).first()
            if identity is None:
                provider.identity_model.objects.create(user=user, login=login, **identity_fields)
            elif any(getattr(identity, field) != value for field, value in identity_fields.items()):
                raise OAuthFlowError('conflict')
            elif identity.login != login:
                provider.identity_model.objects.filter(pk=identity.pk).update(login=login)
    except IntegrityError:
        raise OAuthFlowError('conflict') from None


@method_decorator(never_cache, name='dispatch')
class OAuthStartView(View):
    provider = None

    def get(self, request):
        destination = _safe_destination(request.GET.get('redirect'))
        config = self.provider.config()
        if config is None:
            return _finish(self.provider, 'unavailable', destination=destination)
        url, browser = _begin_attempt(self.provider, config, destination)
        response = HttpResponseRedirect(url)
        response['Referrer-Policy'] = 'no-referrer'
        return _set_browser_cookie(response, self.provider.browser_cookie_name(config), browser)


@method_decorator(never_cache, name='dispatch')
class OAuthCallbackView(View):
    provider = None

    def get(self, request):
        config = self.provider.config()
        cookie_name = self.provider.browser_cookie_name(config)
        browser = request.COOKIES.get(cookie_name, '')
        binding = browser.startswith('b')
        if config is None:
            return _finish(self.provider, 'unavailable', binding=binding)
        states = request.GET.getlist('state')
        attempt = _claim_attempt(self.provider, states[0], browser) if len(states) == 1 else None
        if attempt is None:
            return _finish(self.provider, 'expired', binding=binding)

        binding = attempt.user_id is not None
        result_options = {
            'binding': binding, 'destination': attempt.redirect_path, 'cookie_to_clear': cookie_name,
        }
        if binding and not _refresh_belongs_to(request, attempt.user_id):
            return _finish(self.provider, 'expired', **result_options)
        if request.GET.get('error') == 'access_denied':
            return _finish(self.provider, 'cancelled', **result_options)
        if request.GET.get('error'):
            return _finish(self.provider, 'failed', **result_options)
        codes = request.GET.getlist('code')
        if not codes or codes == ['']:
            return _finish(self.provider, 'cancelled', **result_options)
        if len(codes) != 1 or not re.fullmatch(r'[\x21-\x7e]{1,2048}', codes[0]):
            return _finish(self.provider, 'failed', **result_options)

        try:
            account = self.provider.fetch_identity(*config, codes[0])
            identity_fields = self.provider.identity_fields(config[0], account.subject)
            if binding:
                _bind_identity(self.provider, attempt.user_id, identity_fields, account.login)
                return _finish(self.provider, 'bound', **result_options)

            user, created = _sign_in(self.provider, identity_fields, account)
            status = self.provider.created_status if created else 'success'
            response = _finish(self.provider, status, **result_options)
            response.set_cookie(
                'refresh_token', str(RefreshToken.for_user(user)), httponly=True, samesite='Lax',
                secure=cookie_name.startswith('__Host-'), domain=settings.AUTH_COOKIE_DOMAIN,
                max_age=int(api_settings.REFRESH_TOKEN_LIFETIME.total_seconds()),
            )
            return response
        except OAuthFlowError as exc:
            return _finish(self.provider, str(exc), **result_options)
        except (requests.RequestException, ValueError, DatabaseError) as exc:
            # Provider exceptions may contain credentials or codes. Keep only the exception class in logs.
            logger.warning('%s OAuth 完成失败 (%s)', self.provider.label, type(exc).__name__)
            return _finish(self.provider, 'failed', **result_options)


@method_decorator(never_cache, name='dispatch')
class OAuthBindingView(APIView):
    permission_classes = [IsAuthenticated]
    provider = None

    def get(self, request):
        identity = self.provider.identity_model.objects.filter(user=request.user).first()
        return Response({'result': 'success', 'enabled': self.provider.config() is not None,
                         'bound': identity is not None, 'login': identity.login if identity else ''})

    def post(self, request):
        config = self.provider.config()
        label = self.provider.label
        if config is None:
            return Response({'result': f'{label} 登录暂未配置'}, status=503)
        if not _refresh_belongs_to(request, request.user.pk):
            return Response({'result': f'请重新登录后再绑定 {label}'}, status=409)
        if self.provider.identity_model.objects.filter(user=request.user).exists():
            return Response({'result': f'当前账户已绑定 {label}'}, status=409)
        url, browser = _begin_attempt(self.provider, config, user=request.user)
        response = Response({'result': 'success', 'authorization_url': url})
        return _set_browser_cookie(response, self.provider.browser_cookie_name(config), browser)
