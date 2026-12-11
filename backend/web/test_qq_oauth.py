import json
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from requests import Response
from requests.exceptions import Timeout
from rest_framework_simplejwt.tokens import RefreshToken

from web.models.qq import QQIdentity
from web.models.user import UserProfile


QQ_HOST = 'https://graph.qq.com'
QQ_APP_ID = '101234567'
QQ_OPENID = 'A01234567890ABCDEF01234567890ABCD'
QQ_CALLBACK = 'https://kingpole.xyz/api/user/account/qq/callback'
QQ_TOKEN = 'test-qq-provider-token'


def provider_response(body):
    response = Response()
    response.status_code = 200
    response.encoding = 'utf-8'
    response._content = (json.dumps(body) if isinstance(body, dict) else body).encode('utf-8')
    return response


def qq_replies(*, app_id=QQ_APP_ID, legacy=False):
    identity = {'client_id': app_id, 'openid': QQ_OPENID}
    return [
        provider_response(f'access_token={QQ_TOKEN}&expires_in=3600' if legacy else {'access_token': QQ_TOKEN}),
        provider_response(f'callback( {json.dumps(identity)} );' if legacy else identity),
        provider_response({'ret': 0, 'nickname': '测试昵称', 'figureurl_qq_2': 'https://q.qlogo.cn/qqapp/test/100'}),
    ]


@override_settings(
    ALLOWED_HOSTS=['kingpole.xyz'],
    AUTH_COOKIE_DOMAIN='.kingpole.xyz',
    QQ_APP_ID=QQ_APP_ID,
    QQ_APP_KEY='test-qq-app-key',
    QQ_REDIRECT_URI=QQ_CALLBACK,
    GITEE_CLIENT_ID='test-gitee-client',
    GITEE_CLIENT_SECRET='test-gitee-secret',
    GITEE_REDIRECT_URI='https://kingpole.xyz/api/user/account/gitee/callback/',
)
class QQOAuthTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST='kingpole.xyz')
        self.start_url = reverse('qq-oauth-start')
        self.callback_url = reverse('qq-oauth-callback')
        self.binding_url = reverse('qq-oauth-binding')

    def start(self, redirect='/friend/?tab=recent'):
        response = self.client.get(self.start_url, {'redirect': redirect}, secure=True)
        self.assertEqual(response.status_code, 302, response.content)
        target = urlsplit(response['Location'])
        self.assertEqual((target.scheme, target.netloc, target.path), ('https', 'graph.qq.com', '/oauth2.0/authorize'))
        params = parse_qs(target.query)
        self.assertEqual(params['response_type'], ['code'])
        self.assertEqual(params['client_id'], [QQ_APP_ID])
        self.assertEqual(params['redirect_uri'], [QQ_CALLBACK])
        self.assertEqual(params['scope'], ['get_user_info'])
        self.assertNotIn('client_secret', params)
        return params['state'][0]

    def callback(self, state, code='test-qq-code', **extra):
        return self.client.get(self.callback_url, {'state': state, 'code': code, **extra}, secure=True)

    def assert_destination(self, response, result, *, profile=False, redirect=None):
        self.assertEqual(response.status_code, 302, response.content)
        target = urlsplit(response['Location'])
        self.assertIn(target.netloc, ('', 'kingpole.xyz'))
        self.assertEqual(target.path, '/user/profile/' if profile else '/user/account/login/')
        params = parse_qs(target.query)
        self.assertEqual(params.get('qq'), [result])
        if redirect is not None:
            self.assertEqual(params.get('redirect'), [redirect])
        self.assertTrue({'access', 'access_token', 'refresh_token', 'code', 'state', 'openid'}.isdisjoint(params))

    def sign_in(self, user):
        refresh = RefreshToken.for_user(user)
        self.client.cookies['refresh_token'] = str(refresh)
        return {'HTTP_AUTHORIZATION': f'Bearer {refresh.access_token}'}

    def begin_binding(self, user):
        auth = self.sign_in(user)
        response = self.client.post(self.binding_url, {}, secure=True, **auth)
        self.assertEqual(response.status_code, 200, response.content)
        authorize = urlsplit(response.json()['authorization_url'])
        self.assertEqual((authorize.scheme, authorize.netloc, authorize.path), ('https', 'graph.qq.com', '/oauth2.0/authorize'))
        return auth, parse_qs(authorize.query)['state'][0]

    @override_settings(QQ_APP_KEY='')
    def test_unconfigured_provider_returns_a_useful_result(self):
        response = self.client.get(self.start_url, {'redirect': '/friend/'}, secure=True)
        self.assert_destination(response, 'unavailable', redirect='/friend/')
        self.assertNotIn('refresh_token', response.cookies)

    @patch('web.views.user.account.qq.requests.get')
    def test_first_authorization_creates_a_local_user_and_replay_does_not(self, get):
        get.side_effect = qq_replies() + qq_replies(legacy=True)
        state = self.start()
        response = self.callback(state)
        self.assert_destination(response, 'created', redirect='/friend/?tab=recent')
        self.assertEqual([call.args[0] for call in get.call_args_list], [
            f'{QQ_HOST}/oauth2.0/token', f'{QQ_HOST}/oauth2.0/me', f'{QQ_HOST}/user/get_user_info',
        ])
        token_params = get.call_args_list[0].kwargs['params']
        self.assertEqual(token_params['code'], 'test-qq-code')
        self.assertEqual(token_params['client_secret'], 'test-qq-app-key')
        self.assertEqual(token_params['redirect_uri'], QQ_CALLBACK)
        profile_params = get.call_args_list[2].kwargs['params']
        self.assertEqual(profile_params['openid'], QQ_OPENID)
        self.assertEqual(profile_params['oauth_consumer_key'], QQ_APP_ID)

        identity = QQIdentity.objects.select_related('user').get(app_id=QQ_APP_ID, openid=QQ_OPENID)
        self.assertFalse(identity.user.has_usable_password())
        self.assertNotIn(QQ_OPENID.lower(), identity.user.username.lower())
        profile = UserProfile.objects.get(user=identity.user)
        self.assertEqual(profile.photo.url, 'https://q.qlogo.cn/qqapp/test/100')
        self.assertEqual(identity.login, '测试昵称')
        cookie = response.cookies['refresh_token']
        self.assertEqual(cookie['domain'], '.kingpole.xyz')
        self.assertTrue(cookie['httponly'])
        self.assertTrue(cookie['secure'])
        self.assertEqual(int(RefreshToken(cookie.value)['user_id']), identity.user_id)

        self.assert_destination(self.callback(state), 'expired')
        self.assertEqual(get.call_count, 3)
        UserProfile.objects.filter(user=identity.user).update(photo='user/photos/default.png')
        second = self.callback(self.start(), code='new-qq-code')
        self.assert_destination(second, 'success')
        self.assertEqual(int(RefreshToken(second.cookies['refresh_token'].value)['user_id']), identity.user_id)
        self.assertEqual(UserProfile.objects.get(user=identity.user).photo.url, 'https://q.qlogo.cn/qqapp/test/100')
        self.assertEqual(get_user_model().objects.count(), 1)

    @patch('web.views.user.account.qq.requests.get')
    def test_rejects_foreign_app_and_provider_timeout(self, get):
        get.side_effect = qq_replies(app_id='101234568')[:2]
        self.assert_destination(self.callback(self.start()), 'failed')
        self.assertEqual(get.call_count, 2)
        get.side_effect = Timeout
        self.assert_destination(self.callback(self.start()), 'failed')
        self.assertFalse(QQIdentity.objects.exists())

    @patch('web.views.user.account.qq.requests.get')
    def test_identity_is_scoped_to_the_app_and_avatar_host_is_validated(self, get):
        other_user = get_user_model().objects.create_user('previous-app-user')
        QQIdentity.objects.create(user=other_user, app_id='101234568', openid=QQ_OPENID, login='old app')
        replies = qq_replies()
        replies[-1] = provider_response({'ret': 0, 'nickname': '新账号',
                                         'figureurl_qq_2': 'https://q.qlogo.cn.example.org/avatar.png'})
        get.side_effect = replies

        self.assert_destination(self.callback(self.start()), 'created')
        linked_user = QQIdentity.objects.get(app_id=QQ_APP_ID, openid=QQ_OPENID).user
        self.assertNotEqual(linked_user.id, other_user.id)
        self.assertEqual(UserProfile.objects.get(user=linked_user).photo.name, 'user/photos/default.png')

    @patch('web.views.user.account.qq.requests.get')
    def test_provider_and_browser_state_cannot_be_interchanged(self, get):
        gitee = self.client.get(reverse('gitee-oauth-start'), secure=True)
        gitee_state = parse_qs(urlsplit(gitee['Location']).query)['state'][0]
        qq_state = self.start()
        self.assert_destination(self.callback(gitee_state), 'expired')
        another_browser = Client(HTTP_HOST='kingpole.xyz')
        response = another_browser.get(self.callback_url, {'state': qq_state, 'code': 'test-qq-code'}, secure=True)
        self.assert_destination(response, 'expired')
        self.assert_destination(self.callback(qq_state, code='', error='access_denied'), 'cancelled')
        self.assert_destination(self.callback(qq_state), 'expired')
        get.assert_not_called()

    @patch('web.views.user.account.qq.requests.get')
    def test_binding_uses_the_active_local_account_and_preserves_profile(self, get):
        get.side_effect = qq_replies() * 2
        user = get_user_model().objects.create_user('site-owner', password='test-password')
        profile = UserProfile.objects.create(user=user, profile='原有简介')
        self.assertEqual(self.client.post(self.binding_url, {}, secure=True).status_code, 401)
        auth, state = self.begin_binding(user)
        self.assert_destination(self.callback(state), 'bound', profile=True)
        status = self.client.get(self.binding_url, secure=True, **auth).json()
        self.assertEqual(status, {'result': 'success', 'enabled': True, 'bound': True, 'login': '测试昵称'})
        self.assertEqual(QQIdentity.objects.get(app_id=QQ_APP_ID, openid=QQ_OPENID).user_id, user.id)
        profile.refresh_from_db()
        self.assertEqual(profile.profile, '原有简介')
        self.assertEqual(profile.photo.name, 'user/photos/default.png')

        other = get_user_model().objects.create_user('other-owner')
        _, state = self.begin_binding(other)
        self.assert_destination(self.callback(state), 'conflict', profile=True)
        self.assertEqual(QQIdentity.objects.get(app_id=QQ_APP_ID, openid=QQ_OPENID).user_id, user.id)

    @patch('web.views.user.account.qq.requests.get')
    def test_existing_session_change_rejects_binding_before_provider_exchange(self, get):
        user = get_user_model().objects.create_user('site-owner')
        other = get_user_model().objects.create_user('other-owner')
        _, state = self.begin_binding(user)
        self.sign_in(other)
        self.assert_destination(self.callback(state), 'expired', profile=True)
        get.assert_not_called()
        self.assertFalse(QQIdentity.objects.exists())
