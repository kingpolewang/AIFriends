from unittest.mock import patch

from django.apps import apps
from django.contrib import admin
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils.timezone import now
from rest_framework.test import APIRequestFactory, force_authenticate

from web.admin import MultiAgentParticipantForm, ProfileAdminForm
from web.models.blog import Blog
from web.models.character import Voice
from web.models.collaboration import MultiAgentMessage, MultiAgentParticipant, MultiAgentRoom, MultiAgentRun
from web.models.listening import ListeningEntry, ListeningRoom
from web.models.music import Song
from web.models.user import UserProfile
from web.services.multi_agent_schema import MultiAgentSchemaNotReady, require_multi_agent_schema
from web.views.multi_agent import MultiAgentRoomListView


class RoomLoadingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('authorized')
        self.profile = UserProfile.objects.create(user=self.user, can_configure_multi_agent=True)
        self.factory = APIRequestFactory()
        connection._multi_agent_schema_valid_until = 0

    def tearDown(self):
        connection._multi_agent_schema_valid_until = 0

    def request(self, method='get', data=None):
        request = getattr(self.factory, method)('/api/multi-agent/rooms/', data or {}, format='json')
        force_authenticate(request, user=self.user)
        return MultiAgentRoomListView.as_view()(request)

    def test_missing_run_table_returns_migration_hint_before_creating_room(self):
        tables = [table for table in connection.introspection.table_names() if table != MultiAgentRun._meta.db_table]
        with patch.object(connection.introspection, 'table_names', return_value=tables):
            for method in ('get', 'post'):
                response = self.request(method, {'name': '不能重复创建'})
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.data['code'], 'database_migration_required')
                self.assertIn('迁移', response.data['result'])
        self.assertEqual(MultiAgentRoom.objects.count(), 0)
        self.assertEqual(self.request().status_code, 200)  # failed checks do not remain cached

    def test_missing_message_status_column_is_detected_before_querying_messages(self):
        original = connection.introspection.get_table_description

        def old_description(cursor, table):
            columns = original(cursor, table)
            return [column for column in columns if column.name != 'status'] if table == MultiAgentMessage._meta.db_table else columns

        with patch.object(connection.introspection, 'get_table_description', side_effect=old_description):
            self.assertEqual(self.request().status_code, 503)

    def test_ungranted_user_sees_permission_state_even_during_pending_migration(self):
        self.profile.can_configure_multi_agent = False; self.profile.save()
        with patch('web.views.multi_agent.require_multi_agent_schema') as check:
            response = self.request()
        check.assert_not_called()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data['can_use_multi_agent'])

    def test_room_list_batches_active_runs_and_never_returns_keys(self):
        for index in range(12):
            room = MultiAgentRoom.objects.create(owner=self.profile, name=f'房间 {index}')
            MultiAgentParticipant.objects.create(room=room, display_name='AI', api_key='hidden-test-secret')
            MultiAgentRun.objects.create(room=room, initiator=self.profile)
        require_multi_agent_schema()
        with CaptureQueriesContext(connection) as queries:
            response = self.request()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['rooms']), 12)
        self.assertTrue(all(room['active_run']['can_control'] for room in response.data['rooms']))
        self.assertLessEqual(len(queries), 5)
        self.assertNotIn('hidden-test-secret', str(response.data))


class ContentAdminTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('admin', password='test')
        self.profile = UserProfile.objects.create(user=self.user)
        self.client.force_login(self.user)
        self.request = APIRequestFactory().post('/admin/')
        self.request.user = self.user

    def test_all_content_models_have_working_admin_lists(self):
        for model in apps.get_app_config('web').get_models():
            with self.subTest(model=model._meta.model_name):
                self.assertIn(model, admin.site._registry)
                response = self.client.get(f'/admin/web/{model._meta.model_name}/')
                self.assertEqual(response.status_code, 200)

    def test_populated_content_pages_and_searches_render(self):
        room = MultiAgentRoom.objects.create(owner=self.profile, name='中文讨论')
        participant = MultiAgentParticipant.objects.create(room=room, display_name='测试角色', use_system_api=False,
            api_base='https://example.com/v1', api_key='hidden-admin-test-key')
        Blog.objects.create(author=self.profile, title='测试文章', content='正文包含检索词')
        Voice.objects.create(name='测试音色', voice_id='test-voice')
        for url in [f'/admin/web/multiagentroom/{room.id}/change/', f'/admin/web/multiagentparticipant/{participant.id}/change/',
                    f'/admin/web/userprofile/{self.profile.id}/change/', '/admin/web/blog/?q=检索词', '/admin/web/voice/?q=test-voice']:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'hidden-admin-test-key')
        self.assertContains(self.client.get('/admin/web/blog/?q=检索词'), '测试文章')

    def test_saved_agent_key_is_retained_when_left_blank(self):
        room = MultiAgentRoom.objects.create(owner=self.profile, name='配置')
        agent = MultiAgentParticipant.objects.create(room=room, display_name='AI', use_system_api=False,
            api_base='https://example.com/v1/chat/completions', api_key='saved-test-key')
        data = {'room': room.id, 'display_name': '新名称', 'model_name': 'u2-flash', 'api_base': agent.api_base,
                'api_key': '', 'enabled': True, 'order_number': 0}
        form = MultiAgentParticipantForm(data=data, instance=agent)
        self.assertTrue(form.is_valid(), form.errors)
        form.save(); agent.refresh_from_db()
        self.assertEqual(agent.api_key, 'saved-test-key')
        data['use_system_api'] = True
        form = MultiAgentParticipantForm(data=data, instance=agent)
        self.assertTrue(form.is_valid(), form.errors)
        form.save(); agent.refresh_from_db()
        self.assertEqual((agent.api_base, agent.api_key), ('', ''))

    def test_agent_changes_are_rejected_while_discussion_is_active(self):
        room = MultiAgentRoom.objects.create(owner=self.profile, name='正在讨论')
        agent = MultiAgentParticipant.objects.create(room=room, display_name='AI')
        MultiAgentRun.objects.create(room=room, initiator=self.profile)
        form = MultiAgentParticipantForm(data={'room': room.id, 'display_name': '不应保存', 'use_system_api': True, 'order_number': 0}, instance=agent)
        self.assertFalse(form.is_valid())
        self.assertIn('打断', str(form.errors))

    def test_admin_controls_keep_partial_output_and_do_not_restart_finished_runs(self):
        room = MultiAgentRoom.objects.create(owner=self.profile, name='讨论')
        run = MultiAgentRun.objects.create(room=room, initiator=self.profile)
        message = MultiAgentMessage.objects.create(room=room, run=run, status='streaming', content='保留内容')
        model_admin = admin.site._registry[MultiAgentRun]
        selection = MultiAgentRun.objects.filter(pk=run.id)
        with patch.object(model_admin, 'message_user'):
            model_admin.pause_discussions(self.request, selection)
            run.refresh_from_db(); self.assertEqual(run.status, 'paused')
            model_admin.resume_discussions(self.request, selection)
            run.refresh_from_db(); self.assertEqual(run.status, 'running')
            model_admin.stop_discussions(self.request, selection)
            model_admin.resume_discussions(self.request, selection)
        run.refresh_from_db(); message.refresh_from_db()
        self.assertEqual(run.status, 'stopped')
        self.assertEqual((message.status, message.content), ('interrupted', '保留内容'))

    def test_admin_queue_edit_notifies_online_listeners(self):
        room = ListeningRoom.objects.create(owner=self.profile, name='一起听歌')
        song = Song.objects.create(uploader=self.profile, title='音乐', audio='test.mp3')
        entry = ListeningEntry.objects.create(room=room, song=song, requested_by=self.profile)
        revision = room.revision
        entry.position = 3
        model_admin = admin.site._registry[ListeningEntry]
        model_admin.save_model(self.request, entry, None, True)
        room.refresh_from_db(); self.assertGreater(room.revision, revision)
        revision = room.revision
        model_admin.delete_queryset(self.request, ListeningEntry.objects.filter(pk=entry.id))
        room.refresh_from_db(); self.assertGreater(room.revision, revision)

    def test_profile_form_validates_theme_and_background_opacity(self):
        form = ProfileAdminForm(data={'user': self.user.id, 'profile': '简介', 'theme_style': 3,
            'font_family': 'Noto Sans SC', 'background_opacity': 99}, instance=self.profile)
        self.assertFalse(form.is_valid())
        self.assertIn('background_opacity', form.errors)
