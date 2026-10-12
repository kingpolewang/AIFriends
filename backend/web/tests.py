from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate

from web.models.user import UserProfile
from web.views.user.account.get_user_info import GetUserInfoView
from web.views.user.account.login import LoginView
from web.views.user.account.register import RegisterView


@override_settings(AUTH_COOKIE_DOMAIN=None)
class AccountProfileTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.user = User.objects.create_user(username='legacy-user', password='test-password')

    def login(self, password='test-password'):
        request = self.factory.post('/api/user/account/login/', {
            'username': self.user.username, 'password': password,
        }, format='json')
        return LoginView.as_view()(request)

    def test_login_repairs_missing_profile(self):
        self.assertFalse(UserProfile.objects.filter(user=self.user).exists())
        response = self.login()
        self.assertEqual(response.data['result'], 'success')
        self.assertTrue(response.data['access'])
        self.assertIn('refresh_token', response.cookies)
        self.assertEqual(UserProfile.objects.filter(user=self.user).count(), 1)
        self.login()
        self.assertEqual(UserProfile.objects.filter(user=self.user).count(), 1)

    def test_login_preserves_existing_profile(self):
        profile = UserProfile.objects.create(
            user=self.user, profile='保留我的简介', theme_style=5,
            font_family='LXGW WenKai', background_opacity=75,
            background_image='user/backgrounds/existing.jpg',
        )
        response = self.login()
        self.assertEqual(response.data['result'], 'success')
        profile.refresh_from_db()
        self.assertEqual(profile.profile, '保留我的简介')
        self.assertEqual(profile.theme_style, 5)
        self.assertEqual(profile.font_family, 'LXGW WenKai')
        self.assertEqual(profile.background_opacity, 75)
        self.assertEqual(profile.background_image.name, 'user/backgrounds/existing.jpg')

    def test_wrong_password_does_not_create_profile(self):
        response = self.login(password='incorrect')
        self.assertEqual(response.data['result'], '用户名或密码错误')
        self.assertFalse(UserProfile.objects.filter(user=self.user).exists())

    def test_user_info_repairs_profile_for_existing_session(self):
        request = self.factory.get('/api/user/account/get_user_info/')
        force_authenticate(request, user=self.user)
        response = GetUserInfoView.as_view()(request)
        self.assertEqual(response.data['result'], 'success')
        self.assertEqual(response.data['user_id'], self.user.pk)
        self.assertTrue(UserProfile.objects.filter(user=self.user).exists())

    def test_registration_rolls_back_account_if_profile_creation_fails(self):
        request = self.factory.post('/api/user/account/register/', {
            'username': 'new-user', 'password': 'test-password',
        }, format='json')
        with patch.object(UserProfile.objects, 'create', side_effect=RuntimeError('simulated failure')):
            with self.assertLogs('web.views.user.account.register', level='ERROR'):
                response = RegisterView.as_view()(request)
        self.assertNotEqual(response.data['result'], 'success')
        self.assertFalse(User.objects.filter(username='new-user').exists())

    def test_registration_creates_account_and_profile(self):
        request = self.factory.post('/api/user/account/register/', {
            'username': 'new-user', 'password': 'test-password',
        }, format='json')
        response = RegisterView.as_view()(request)
        self.assertEqual(response.data['result'], 'success')
        self.assertTrue(UserProfile.objects.filter(user__username='new-user').exists())
