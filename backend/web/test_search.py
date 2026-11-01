from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from web.models.blog import Blog, Tag
from web.models.character import Character
from web.models.friend import Friend
from web.models.music import Playlist, PlaylistSong, Song
from web.models.user import UserProfile
from web.services.search import pagination, search_query
from web.views.blog.get_all_blog import GetAllBlogsView
from web.views.friend.get_list import GetListFriendView
from web.views.homepage.index import HomePageIndexView
from web.views.music import PlaylistListView, SongDetailView, SongListView


class SearchInputTests(SimpleTestCase):
    def test_shared_normalization_and_bounded_input(self):
        self.assertEqual(search_query('  ＡＩ\n  音乐\t '), 'AI 音乐')
        for value in ('a' * 81, ' '.join(['word'] * 9)):
            with self.assertRaises(ValueError):
                search_query(value)
        self.assertEqual(pagination({}, default=6, maximum=12), (0, 6))
        self.assertEqual(pagination({'items_count': -9, 'page_size': 999}), (0, 60))
        with self.assertRaises(ValueError):
            pagination({'items_count': 'invalid'})


class SearchTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('search-owner')
        self.other = User.objects.create_user('other-owner')
        self.profile = UserProfile.objects.create(user=self.user)
        self.other_profile = UserProfile.objects.create(user=self.other)
        self.factory = APIRequestFactory()

    def get(self, view, params=None, user=None, **kwargs):
        request = self.factory.get('/api/search/', params or {})
        force_authenticate(request, user=user or self.user)
        return view.as_view()(request, **kwargs)

    def blog(self, title, content='', public=True):
        return Blog.objects.create(author=self.profile, title=title, content=content, is_public=public)

    def song(self, title, **kwargs):
        return Song.objects.create(uploader=self.profile, title=title, audio='music/test.mp3', **kwargs)

    def test_blog_words_match_across_title_body_and_multiple_tags_without_duplicates(self):
        blog = self.blog('Django 实践', '数据库优化')
        blog.tags.add(Tag.objects.create(name='Vue'), Tag.objects.create(name='Vue3'))
        self.blog('Django 其他', '只有部分关键词')
        self.blog('Django Vue 私密', '数据库优化', public=False)
        response = self.get(GetAllBlogsView, {'q': 'Django Vue 数据库'})
        self.assertEqual([item['id'] for item in response.data['blogs']], [blog.id])
        self.assertFalse(response.data['has_more'])

    def test_blog_title_matches_rank_above_body_matches_and_return_only_excerpts(self):
        title = self.blog('月光', '正文')
        self.blog('另一篇', '月光' * 20000)
        with self.assertNumQueries(2):  # rows with author + tags; no deferred-body reads
            response = self.get(GetAllBlogsView, {'q': '月光'})
        self.assertEqual(response.data['blogs'][0]['id'], title.id)
        self.assertTrue(all('content' not in item and len(item['excerpt']) <= 180 for item in response.data['blogs']))

    def test_blog_exact_final_page_has_no_extra_page(self):
        for index in range(6):
            self.blog(f'文章 {index}')
        self.assertFalse(self.get(GetAllBlogsView, {'page_size': 6}).data['has_more'])

    def test_character_legacy_query_missing_images_and_relevance(self):
        exact = Character.objects.create(author=self.profile, name='星海', profile='温柔' * 20000)
        Character.objects.create(author=self.profile, name='其他', profile='星海')
        with self.assertNumQueries(1):
            response = self.get(HomePageIndexView, {'search_query': '星海', 'page_size': 1})
        self.assertEqual(response.data['characters'][0]['id'], exact.id)
        self.assertEqual(response.data['characters'][0]['photo'], '')
        self.assertEqual(len(response.data['characters'][0]['profile']), 240)
        self.assertTrue(response.data['has_more'])

    def test_friend_search_covers_unloaded_friends_and_keeps_ownership(self):
        target = Character.objects.create(author=self.profile, name='远方 星海', profile='温柔')
        own = Friend.objects.create(me=self.profile, character=target)
        Friend.objects.create(me=self.other_profile, character=target)
        for index in range(23):
            character = Character.objects.create(author=self.profile, name=f'其他 {index}', profile='介绍')
            Friend.objects.create(me=self.profile, character=character)
        response = self.get(GetListFriendView, {'q': '星海 温柔'})
        self.assertEqual([item['id'] for item in response.data['friends']], [own.id])
        self.assertFalse(response.data['has_more'])

    def test_music_words_span_metadata_and_lyrics_but_lists_do_not_transmit_lyrics(self):
        song = self.song('晚风', artist='测试歌手', lyrics='在远方 等月光' * 10000)
        self.song('晚风其他', artist='别的歌手', lyrics='不匹配')
        with self.assertNumQueries(1):
            response = self.get(SongListView, {'q': '晚风 测试 月光'})
        self.assertEqual([item['id'] for item in response.data['songs']], [song.id])
        self.assertNotIn('lyrics', response.data['songs'][0])
        detail = self.get(SongDetailView, song_id=song.id).data['song']
        self.assertEqual(detail['lyrics'], song.lyrics)
        self.assertTrue(detail['can_edit'])

    def test_music_pagination_has_stable_nonoverlapping_pages_and_accurate_end(self):
        for index in range(5):
            self.song(f'月光 {index}')
        first = self.get(SongListView, {'q': '月光', 'page_size': 3}).data
        second = self.get(SongListView, {'q': '月光', 'page_size': 3, 'items_count': 3}).data
        self.assertTrue(first['has_more']); self.assertFalse(second['has_more'])
        self.assertEqual(len(first['songs']) + len(second['songs']), 5)
        self.assertFalse({item['id'] for item in first['songs']} & {item['id'] for item in second['songs']})

    def test_music_title_relevance_and_explicit_popularity_sort(self):
        exact = self.song('月光', lyrics='正文')
        popular = self.song('别的歌曲', lyrics='月光', play_count=9)
        self.assertEqual(self.get(SongListView, {'q': '月光'}).data['songs'][0]['id'], exact.id)
        self.assertEqual(self.get(SongListView, {'q': '月光', 'sort': 'popular'}).data['songs'][0]['id'], popular.id)

    def test_playlist_songs_are_lightweight_but_playable(self):
        song = self.song('歌单歌曲', lyrics='歌词' * 10000)
        playlist = Playlist.objects.create(owner=self.profile, name='歌单')
        PlaylistSong.objects.create(playlist=playlist, song=song)
        response = self.get(PlaylistListView)
        item = response.data['playlists'][0]['songs'][0]
        self.assertNotIn('lyrics', item); self.assertTrue(item['audio'])
        self.assertEqual(response.data['playlists'][0]['song_count'], 1)

    def test_invalid_search_input_is_reported_consistently(self):
        for view in (GetAllBlogsView, HomePageIndexView, SongListView, GetListFriendView):
            for params in ({'q': 'a' * 81}, {'q': ' '.join(['word'] * 9)}, {'items_count': 'bad'}):
                with self.subTest(view=view.__name__, params=params):
                    self.assertEqual(self.get(view, params).status_code, 400)

    def test_search_metacharacters_are_literal(self):
        expected = self.song('100% 完成')
        self.song('1000 完成')
        response = self.get(SongListView, {'q': '100%'})
        self.assertEqual([item['id'] for item in response.data['songs']], [expected.id])
