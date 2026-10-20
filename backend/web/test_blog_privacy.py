from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from web.models.blog import Blog
from web.models.user import UserProfile
from web.views.blog.blog.create_blog import CreateBlogView
from web.views.blog.blog.get_blog_detail import GetBlogDetailView
from web.views.blog.blog.get_my_list import GetMyListView
from web.views.blog.blog.update_blog import UpdateBlogView
from web.views.blog.blog.visibility import BlogVisibilityView
from web.views.blog.get_all_blog import GetAllBlogsView


class BlogPrivacyTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user('owner')
        self.other = User.objects.create_user('other')
        self.staff = User.objects.create_user('moderator', is_staff=True)
        self.profile = UserProfile.objects.create(user=self.owner)
        self.public = Blog.objects.create(author=self.profile, title='公开文章', content='共同搜索词')
        self.private = Blog.objects.create(author=self.profile, title='私密文章', content='共同搜索词 隐藏关键字', is_public=False)
        self.factory = APIRequestFactory()

    def call(self, view, user=None, method='get', data=None, **kwargs):
        request = getattr(self.factory, method)('/api/blog/', data or {})
        if user:
            force_authenticate(request, user=user)
        return view.as_view()(request, **kwargs)

    def test_hall_and_search_never_expose_private_articles_even_to_owner(self):
        for user in (None, self.owner, self.other, self.staff):
            for query in ('', '共同搜索词', '隐藏关键字', '私密文章'):
                response = self.call(GetAllBlogsView, user, data={'q': query})
                self.assertEqual(response.status_code, 200)
                self.assertNotIn(self.private.id, [row['id'] for row in response.data['blogs']])

    def test_private_detail_requires_author_or_staff_and_does_not_disclose_existence(self):
        for user, expected in ((None, 404), (self.other, 404), (self.owner, 200), (self.staff, 200)):
            response = self.call(GetBlogDetailView, user, blog_id=self.private.id)
            self.assertEqual(response.status_code, expected)
            self.assertEqual(response['Cache-Control'], 'private, no-store')
            if expected == 404:
                self.assertNotIn('blog', response.data)
        self.assertEqual(self.call(GetBlogDetailView, blog_id=self.public.id).status_code, 200)

    def test_own_management_returns_private_flag_without_accepting_another_user_id(self):
        response = self.call(GetMyListView, self.owner)
        self.assertEqual({row['id']: row['is_public'] for row in response.data['blogs']}, {self.public.id: True, self.private.id: False})
        response = self.call(GetMyListView, self.other, data={'user_id': self.owner.id})
        self.assertEqual(response.data['blogs'], [])

    def test_create_defaults_public_for_existing_clients_and_supports_private(self):
        for flag in (None, 'false', 'true'):
            data = {'title': '新文章', 'content': '正文'}
            if flag is not None:
                data['is_public'] = flag
            response = self.call(CreateBlogView, self.owner, 'post', data)
            self.assertEqual(response.data['result'], 'success')
            self.assertEqual(Blog.objects.latest('id').is_public, flag != 'false')

    def test_invalid_visibility_is_rejected_without_creating_article(self):
        count = Blog.objects.count()
        response = self.call(CreateBlogView, self.owner, 'post', {'title': '错误', 'content': '正文', 'is_public': 'maybe'})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Blog.objects.count(), count)

    def test_update_omitting_visibility_keeps_private_and_can_publish_explicitly(self):
        data = {'blog_id': self.private.id, 'title': '已编辑', 'content': '新正文'}
        response = self.call(UpdateBlogView, self.owner, 'post', data)
        self.assertEqual(response.data['result'], 'success')
        self.private.refresh_from_db(); self.assertFalse(self.private.is_public)
        response = self.call(UpdateBlogView, self.owner, 'post', {**data, 'is_public': 'true'})
        self.assertEqual(response.data['result'], 'success')
        self.private.refresh_from_db(); self.assertTrue(self.private.is_public)

    def test_visibility_toggle_is_owner_only_and_does_not_change_body(self):
        for user, expected in ((None, 403), (self.other, 404), (self.owner, 200)):
            response = self.call(BlogVisibilityView, user, 'post', {'blog_id': self.public.id, 'is_public': 'false'})
            self.assertIn(response.status_code, (401, 403) if user is None else (expected,))
        self.public.refresh_from_db()
        self.assertFalse(self.public.is_public)
        self.assertEqual(self.public.content, '共同搜索词')
        self.assertEqual(self.call(GetBlogDetailView, self.other, blog_id=self.public.id).status_code, 404)
        self.assertEqual(self.call(BlogVisibilityView, self.owner, 'post', {'blog_id': self.public.id}).status_code, 400)
