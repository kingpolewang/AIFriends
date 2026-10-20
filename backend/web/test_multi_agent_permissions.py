import json
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth.models import Permission, User
from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from web.admin import CommunityUserAdmin, grant_multi_agent, revoke_multi_agent
from web.models.collaboration import MultiAgentMessage, MultiAgentRoom
from web.models.user import UserProfile
from web.services.multi_agent_permissions import can_use_multi_agent
from web.views.multi_agent import MultiAgentMessageView, MultiAgentRoomListView


class MultiAgentPermissionTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.admin_user = User.objects.create_superuser('site-admin', password='test')
        self.user = User.objects.create_user('community-user')
        self.profile = UserProfile.objects.create(user=self.user, theme_style=5, profile='保留简介')
        self.room = MultiAgentRoom.objects.create(owner=self.profile, name='受保护的房间')
        self.user_admin = admin.site._registry[User]

    def message_request(self, method='post', accept='application/json'):
        request = getattr(self.factory, method)('/api/multi-agent/messages/', {'message': '讨论问题'}, format='json', HTTP_ACCEPT=accept)
        force_authenticate(request, user=self.user)
        return MultiAgentMessageView.as_view()(request, room_id=self.room.id)

    def admin_request(self):
        request = self.factory.post('/admin/auth/user/')
        request.user = self.admin_user
        return request

    def test_ungranted_user_cannot_start_api_calls_or_write_messages(self):
        with patch('web.views.multi_agent.stream_chat_completion') as completion:
            response = self.message_request()
            self.assertEqual(response.status_code, 403)
            completion.assert_not_called()
        self.assertEqual(MultiAgentMessage.objects.count(), 0)
        self.assertEqual(self.message_request(method='get').status_code, 403)

    def test_denied_sse_request_returns_readable_json(self):
        response = self.message_request(accept='text/event-stream')
        response.render()
        self.assertEqual(response.status_code, 403)
        self.assertIn('尚未授权', json.loads(response.content)['detail'])

    def test_room_list_does_not_expose_rooms_to_ungranted_user(self):
        request = self.factory.get('/api/multi-agent/rooms/')
        force_authenticate(request, user=self.user)
        response = MultiAgentRoomListView.as_view()(request)
        self.assertFalse(response.data['can_use_multi_agent'])
        self.assertEqual(response.data['rooms'], [])

    def test_authorized_user_can_read_conversations(self):
        self.profile.can_configure_multi_agent = True
        self.profile.save()
        self.assertEqual(self.message_request(method='get').status_code, 200)

    def test_admin_grant_and_revoke_apply_to_existing_login_immediately(self):
        selection = User.objects.filter(id=self.user.id)
        with patch.object(self.user_admin, 'message_user'):
            grant_multi_agent(self.user_admin, self.admin_request(), selection)
            self.assertEqual(self.message_request(method='get').status_code, 200)
            revoke_multi_agent(self.user_admin, self.admin_request(), selection)
            self.assertEqual(self.message_request(method='get').status_code, 403)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.profile, '保留简介')
        self.assertEqual(self.profile.theme_style, 5)

    def test_grant_repairs_legacy_user_without_profile(self):
        legacy = User.objects.create_user('legacy-account')
        with patch.object(self.user_admin, 'message_user'):
            grant_multi_agent(self.user_admin, self.admin_request(), User.objects.filter(id=legacy.id))
        self.assertTrue(UserProfile.objects.get(user=legacy).can_configure_multi_agent)

    def test_grant_action_requires_profile_management_permission(self):
        staff = User.objects.create_user('limited-admin', is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename='change_user'))
        request = self.factory.get('/admin/auth/user/')
        request.user = staff
        self.assertNotIn('grant_multi_agent', self.user_admin.get_actions(request))

    def test_admin_user_page_contains_permission_inline(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(f'/admin/auth/user/{self.user.id}/change/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '允许使用和配置多 Agent 对话')

    def test_staff_default_access_and_inactive_users_are_consistent(self):
        self.assertTrue(can_use_multi_agent(self.admin_user))
        self.user.is_active = False
        self.profile.can_configure_multi_agent = True
        self.profile.save()
        self.assertFalse(can_use_multi_agent(self.user))
