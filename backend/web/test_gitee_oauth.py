from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from requests.exceptions import Timeout
from rest_framework_simplejwt.tokens import RefreshToken

from web.models.gitee import GiteeIdentity, GiteeOAuthAttempt
from web.models.user import UserProfile


@override_settings(
    ALLOWED_HOSTS=['kingpole.xyz'],
    AUTH_COOKIE_DOMAIN='.kingpole.xyz',
    GITEE_CLIENT_ID='test-gitee-client',
    GITEE_CLIENT_SECRET='test-gitee-secret',
    GITEE_REDIRECT_URI='https://kingpole.xyz/api/user/account/gitee/callback/',
)
class GiteeOAuthTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST='kingpole.xyz')
        self.start_url = reverse('gitee-oauth-start')
        self.callback_url = reverse('gitee-oauth-callback')
        self.binding_url = reverse('gitee-oauth-binding')

    def start(self, redirect='/friend/?room=1'):
        response = self.client.get(self.start_url, {'redirect': redirect}, secure=True)
        self.assertEqual(response.status_code, 302)
        target = urlsplit(response['Location'])
        self.assertEqual((target.scheme, target.netloc, target.path), ('https', 'gitee.com', '/oauth/authorize'))
        params = parse_qs(target.query)
        self.assertEqual(params['client_id'], ['test-gitee-client'])
        self.assertEqual(params['scope'], ['user_info'])
        self.assertEqual(params['response_type'], ['code'])
        self.assertEqual(params['redirect_uri'], ['https://kingpole.xyz/api/user/account/gitee/callback/'])
        self.assertNotIn('client_secret', params)
        return params['state'][0]

    def callback(self, state, code='test-auth-code', **extra):
        return self.client.get(self.callback_url, {'state': state, 'code': code, **extra}, secure=True)

    def assert_destination(self, response, path, result, redirect=None):
        self.assertEqual(response.status_code, 302)
        location = urlsplit(response['Location'])
        self.assertIn(location.netloc, ('', 'kingpole.xyz'))
        self.assertEqual(location.path, path)
        params = parse_qs(location.query)
        self.assertEqual(params.get('gitee'), [result])
        if redirect is not None:
            self.assertEqual(params.get('redirect'), [redirect])
        self.assertTrue({'access', 'refresh_token', 'code', 'state'}.isdisjoint(params))

    def sign_in(self, user):
        refresh = RefreshToken.for_user(user)
        self.client.cookies['refresh_token'] = str(refresh)
        return {'HTTP_AUTHORIZATION': f'Bearer {refresh.access_token}'}

    def begin_binding(self, user):
        auth = self.sign_in(user)
        status = self.client.get(self.binding_url, secure=True, **auth)
        self.assertEqual(status.json()['result'], 'success')
        self.assertTrue(status.json()['enabled'])
        self.assertFalse(status.json()['bound'])
        response = self.client.post(self.binding_url, {}, secure=True, **auth)
        self.assertEqual(response.status_code, 200, response.content)
        parsed = urlsplit(response.json()['authorization_url'])
        self.assertEqual(parsed.netloc, 'gitee.com')
        return auth, parse_qs(parsed.query)['state'][0]

    @override_settings(GITEE_CLIENT_SECRET='')
    def test_unconfigured_login_fails_gracefully(self):
        response = self.client.get(self.start_url, {'redirect': '/friend/'}, secure=True)
        self.assert_destination(response, '/user/account/login/', 'unavailable', '/friend/')
        self.assertNotIn('refresh_token', response.cookies)

    def test_denied_and_invalid_state_never_get_tokens(self):
        state = self.start()
        response = self.callback(state, code='', error='access_denied')
        self.assert_destination(response, '/user/account/login/', 'cancelled', '/friend/?room=1')
        self.assertNotIn('refresh_token', response.cookies)
        self.assert_destination(self.callback(state), '/user/account/login/', 'expired')
        self.assertFalse(get_user_model().objects.exists())

    def test_orphan_callback_cannot_log_in_from_another_browser(self):
        state = self.start()
        response = Client(HTTP_HOST='kingpole.xyz').get(self.callback_url, {'state': state, 'code': 'test-auth-code'}, secure=True)
        self.assert_destination(response, '/user/account/login/', 'expired')
        self.assertNotIn('refresh_token', response.cookies)
        self.assertFalse(get_user_model().objects.exists())

    @patch('web.views.user.account.gitee.requests.get')
    @patch('web.views.user.account.gitee.requests.post')
    def test_first_login_creates_account_and_gets_a_normal_site_session(self, post, get):
        post.return_value.status_code = 200
        post.return_value.json.return_value = {'access_token': 'gitee-token-value'}
        get.return_value.status_code = 200
        avatar = 'https://portrait.gitee.com/uploads/avatars/user/12345.png'
        get.return_value.json.return_value = {
            'id': 12345, 'login': 'gitee-user', 'email': 'owner@example.com', 'avatar_url': avatar,
        }
        existing = get_user_model().objects.create_user('gitee_gitee-user', email='owner@example.com')
        state = self.start()
        self.assertTrue(self.client.cookies['__Host-gitee_oauth_browser']['httponly'])
        self.assertTrue(self.client.cookies['__Host-gitee_oauth_browser']['secure'])

        response = self.callback(state)
        self.assert_destination(response, '/user/account/login/', 'success', '/friend/?room=1')
        token_request = post.call_args
        self.assertEqual(token_request.args[0], 'https://gitee.com/oauth/token')
        self.assertEqual(token_request.kwargs['data']['client_secret'], 'test-gitee-secret')
        self.assertEqual(token_request.kwargs['data']['code'], 'test-auth-code')
        self.assertEqual(get.call_args.args[0], 'https://gitee.com/api/v5/user')
        self.assertEqual(get.call_args.kwargs['headers']['Authorization'], 'Bearer gitee-token-value')

        identity = GiteeIdentity.objects.select_related('user').get(gitee_id=12345)
        self.assertEqual(identity.login, 'gitee-user')
        self.assertNotEqual(identity.user_id, existing.id)
        self.assertFalse(identity.user.has_usable_password())
        self.assertEqual(UserProfile.objects.get(user_id=identity.user_id).photo.url, avatar)
        refresh_cookie = response.cookies['refresh_token']
        self.assertTrue(refresh_cookie['httponly'])
        self.assertTrue(refresh_cookie['secure'])
        self.assertEqual(refresh_cookie['domain'], '.kingpole.xyz')
        self.assertEqual(int(RefreshToken(refresh_cookie.value)['user_id']), identity.user_id)
        refresh = self.client.post('/api/user/account/refresh_token/', secure=True)
        user_info = self.client.get('/api/user/account/get_user_info/', secure=True,
                                    HTTP_AUTHORIZATION=f"Bearer {refresh.json()['access']}")
        self.assertEqual(user_info.json()['user_id'], identity.user_id)
        self.assertEqual(user_info.json()['photo'], avatar)

        self.assert_destination(self.callback(state), '/user/account/login/', 'expired')
        self.assertEqual(post.call_count, 1)
        UserProfile.objects.filter(user_id=identity.user_id).update(photo='user/photos/custom.png')
        get.return_value.json.return_value['login'] = 'gitee-renamed'
        repeat = self.callback(self.start(), code='another-auth-code')
        self.assert_destination(repeat, '/user/account/login/', 'success')
        self.assertEqual(int(RefreshToken(repeat.cookies['refresh_token'].value)['user_id']), identity.user_id)
        self.assertEqual(UserProfile.objects.get(user_id=identity.user_id).photo.name, 'user/photos/custom.png')
        self.assertEqual(get_user_model().objects.count(), 2)

    @patch('web.views.user.account.gitee._fetch_identity', return_value=(12345, 'gitee-user'))
    def test_expired_state_and_external_resume_are_rejected(self, fetch):
        state = self.start()
        GiteeOAuthAttempt.objects.update(expires_at=timezone.now())
        self.assert_destination(self.callback(state), '/user/account/login/', 'expired')
        fetch.assert_not_called()

        for unsafe in ('https://example.org/', '//example.org/', '/%2fexample.org/', '/\\example.org/'):
            with self.subTest(redirect=unsafe):
                response = self.callback(self.start(unsafe))
                self.assert_destination(response, '/user/account/login/', 'success')
                self.assertNotIn('example.org', response['Location'])

    @patch('web.views.user.account.gitee.requests.post', side_effect=Timeout)
    def test_provider_timeout_returns_a_safe_retry_message(self, post):
        response = self.callback(self.start())
        self.assert_destination(response, '/user/account/login/', 'failed', '/friend/?room=1')
        self.assertNotIn('refresh_token', response.cookies)
        self.assertFalse(get_user_model().objects.exists())

    @patch('web.views.user.account.gitee._fetch_identity', return_value=(12345, 'gitee-user'))
    def test_existing_account_can_bind_and_sign_in_with_gitee(self, fetch):
        user = get_user_model().objects.create_user(username='owner', password='test-password')
        original_profile = UserProfile.objects.create(user=user, profile='keep my profile')
        auth, state = self.begin_binding(user)
        self.assert_destination(self.callback(state), '/user/profile/', 'bound')
        self.assertEqual(GiteeIdentity.objects.get(gitee_id=12345).user_id, user.id)
        original_profile.refresh_from_db()
        self.assertEqual(original_profile.profile, 'keep my profile')
        self.assertTrue(self.client.get(self.binding_url, secure=True, **auth).json()['bound'])

        self.client.cookies.clear()
        response = self.callback(self.start())
        self.assert_destination(response, '/user/account/login/', 'success')
        self.assertEqual(int(RefreshToken(response.cookies['refresh_token'].value)['user_id']), user.id)
        self.assertEqual(get_user_model().objects.count(), 1)

    @patch('web.views.user.account.gitee._fetch_identity', return_value=(12345, 'gitee-user'))
    def test_binding_rejects_another_local_session_and_an_already_bound_identity(self, fetch):
        user = get_user_model().objects.create_user('owner')
        other = get_user_model().objects.create_user('other')
        _, state = self.begin_binding(user)
        self.sign_in(other)
        response = self.callback(state)
        self.assert_destination(response, '/user/profile/', 'expired')
        self.assertFalse(GiteeIdentity.objects.exists())
        fetch.assert_not_called()

        GiteeIdentity.objects.create(user=other, gitee_id=12345, login='gitee-user')
        _, state = self.begin_binding(user)
        self.assert_destination(self.callback(state), '/user/profile/', 'conflict')
        self.assertEqual(GiteeIdentity.objects.get(gitee_id=12345).user_id, other.id)

    def test_logout_deletes_refresh_cookie_with_the_same_domain(self):
        user = get_user_model().objects.create_user(username='password-owner', password='test-password')
        response = self.client.post('/api/user/account/logout/', secure=True, **self.sign_in(user))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.cookies['refresh_token']['domain'], '.kingpole.xyz')
        self.assertEqual(str(response.cookies['refresh_token']['max-age']), '0')
