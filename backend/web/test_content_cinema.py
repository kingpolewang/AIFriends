import io
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock, patch
from PIL import Image
from django.contrib.auth.models import User
from django.db import transaction
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils.timezone import now
from rest_framework.test import APIRequestFactory, force_authenticate
from web.models.blog import Blog, Tag
from web.models.blog_image import BlogImage
from web.models.cinema import Movie, MoviePreference, CinemaRoom, CinemaMember, CinemaMessage
from web.models.music import Song, Playlist, PlaylistSong
from web.models.user import UserProfile
from web.services.video_audio_import import extract_video_info, import_error_code
from web.views.blog.blog.create_blog import CreateBlogView
from web.views.blog.blog.update_blog import UpdateBlogView
from web.views.blog.upload_image import BlogImageUploadView
from web.views.user.profile.update import UpdateProfileView
from web.views.music import SongShareView, PlaylistListView, PlaylistDetailView, PlaylistOrderView, PlaylistCopyView
from web.views.cinema import (MovieListView, MovieDetailView, MoviePreferenceView, CinemaRoomListView,
    MoviePlaybackView, MovieResolveView, CinemaRoomJoinView, CinemaRoomDetailView, CinemaRoomControlView, CinemaMessagesView)
from web.services.remote_media import RemoteMediaError


def png():
    file = io.BytesIO(); Image.new('RGB', (8,8), 'blue').save(file,'PNG')
    return SimpleUploadedFile('fixture.png', file.getvalue(), content_type='image/png')


class ContentCinemaTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('author')
        self.other = User.objects.create_user('viewer')
        self.profile = UserProfile.objects.create(user=self.user)
        self.other_profile = UserProfile.objects.create(user=self.other)
        root = Path(__file__).resolve().parents[2]/'.tmp-media-tests'; root.mkdir(exist_ok=True)
        self.root = root
        self.folder = tempfile.TemporaryDirectory(dir=root)
        self.override = override_settings(MEDIA_ROOT=self.folder.name)
        self.override.enable()
        self.factory = APIRequestFactory()

    def tearDown(self):
        self.override.disable()
        self.assertEqual(Path(self.folder.name).resolve().parent, self.root.resolve())
        self.folder.cleanup()

    def call(self, view, method='get', data=None, actor='owner', format='json', **kwargs):
        request = getattr(self.factory, method)('/api/test/', data or {}, format=format)
        user = {'owner': self.user, 'other': self.other, 'guest': None}[actor]
        if user:
            force_authenticate(request, user=user)
        return view.as_view()(request, **kwargs)

    def movie(self, **kwargs):
        return Movie.objects.create(owner=self.profile, title='测试电影', source_url='https://media.example/movie.mp4', duration=120, **kwargs)

    def room(self, **kwargs):
        room = CinemaRoom.objects.create(owner=self.profile, name='一起看', movie=self.movie(), **kwargs)
        CinemaMember.objects.create(room=room,user=self.profile)
        return room

    def upload(self, draft, actor='owner'):
        response = self.call(BlogImageUploadView, 'post', {'draft_id':str(draft),'file':png()}, actor=actor,format='multipart')
        self.assertEqual(response.status_code,200)
        return BlogImage.objects.get(pk=response.data['data']['image_id'])

    def test_blog_publishes_json_without_tags_and_repairs_missing_profile(self):
        self.other_profile.delete()
        response = self.call(CreateBlogView,'post',{'title':'文章','content':'正文'},actor='other')
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.data['result'],'success')
        self.assertEqual(Blog.objects.get(pk=response.data['blog_id']).author.user_id,self.other.id)

    def test_blog_json_and_multipart_tags_are_supported(self):
        for format in ('json','multipart'):
            response = self.call(CreateBlogView,'post',{'title':'文章','content':'正文','tags':['vue','latex']},format=format)
            blog=Blog.objects.get(pk=response.data['blog_id'])
            self.assertEqual(set(blog.tags.values_list('name',flat=True)),{'vue','latex'})
            edit=self.call(UpdateBlogView,'post',{'blog_id':blog.id,'title':'新标题','content':'已编辑','tags':['python']})
            self.assertEqual(edit.data['result'],'success')
        self.assertEqual(self.call(CreateBlogView,'post',{'title':'x','content':'y','tags':['x'*11]}).status_code,400)

    def test_publication_removes_unused_own_draft_uploads_only(self):
        draft=uuid.uuid4(); used=self.upload(draft); unused=self.upload(draft)
        parallel=self.upload(uuid.uuid4()); foreign=self.upload(draft,actor='other')
        content=f'![图]({used.file.url})'
        with self.captureOnCommitCallbacks(execute=True):
            response=self.call(CreateBlogView,'post',{'title':'图文','content':content,'draft_id':str(draft)})
        self.assertEqual(response.data['result'],'success')
        self.assertTrue(used.file.storage.exists(used.file.name)); self.assertFalse(unused.file.storage.exists(unused.file.name))
        self.assertTrue(BlogImage.objects.filter(pk=parallel.pk).exists()); self.assertTrue(BlogImage.objects.filter(pk=foreign.pk).exists())
        used.refresh_from_db(); self.assertEqual(used.blog_id,response.data['blog_id'])

    def test_edit_keeps_shared_blog_image_then_deletion_removes_last_reference(self):
        draft=uuid.uuid4(); image=self.upload(draft)
        first=Blog.objects.create(author=self.profile,title='一',content=f'![图]({image.file.url})')
        image.blog=first; image.save()
        second=Blog.objects.create(author=self.other_profile,title='二',content=f'![复用]({image.file.url})')
        with self.captureOnCommitCallbacks(execute=True):
            result=self.call(UpdateBlogView,'post',{'blog_id':first.id,'title':'无图','content':'删除了图片'})
        self.assertEqual(result.data['result'],'success'); self.assertTrue(image.file.storage.exists(image.file.name))
        with self.captureOnCommitCallbacks(execute=True):
            second.delete(); first.delete()
        from web.services.blog_images import discard_unused_image
        discard_unused_image(image.pk)
        self.assertFalse(image.file.storage.exists(image.file.name))

    def test_cover_url_is_stored_and_returned_without_downloading(self):
        url='https://images.example/cover.png?size=large'
        with patch('web.services.remote_media.open_public_url') as network:
            response=self.call(CreateBlogView,'post',{'title':'外链封面','content':'正文','cover_photo':url})
            row=Blog.objects.get(pk=response.data['blog_id'])
            self.assertEqual(row.cover_photo.name,url); self.assertEqual(row.cover_photo.url,url)
            network.assert_not_called()
        self.assertEqual(list(Path(self.folder.name).rglob('*')),[])

    def test_profile_external_images_persist_and_invalid_schemes_are_rejected(self):
        data={'username':'author','profile':'简介','photo':'https://images.example/avatar.jpg','background_image':'https://images.example/bg.jpg'}
        response=self.call(UpdateProfileView,'post',data)
        self.assertEqual(response.data['result'],'success')
        self.profile.refresh_from_db(); self.assertEqual(self.profile.photo.url,data['photo'])
        self.assertEqual(self.profile.background_image.url,data['background_image'])
        for value in ('javascript:alert(1)','http://127.0.0.1/test.png','file:///private/image.png'):
            response=self.call(UpdateProfileView,'post',{**data,'photo':value})
            self.assertEqual(response.status_code,400)

    def test_song_share_works_without_auth_and_cannot_modify(self):
        song=Song.objects.create(uploader=self.profile,title='分享单曲',audio='music/audio/fixture.mp3',lyrics='歌词')
        response=self.call(SongShareView,actor='guest',song_id=song.id)
        self.assertEqual(response.status_code,200); self.assertFalse(response.data['song']['can_edit'])
        self.assertEqual(response.data['song']['lyrics'],'歌词')
        self.assertEqual(self.call(SongShareView,'patch',{'title':'改名'},actor='guest',song_id=song.id).status_code,405)
        self.call(SongShareView,'post',actor='guest',song_id=song.id)
        song.refresh_from_db(); self.assertEqual(song.play_count,1)

    def test_playlist_privacy_and_lightweight_summary(self):
        private=Playlist.objects.create(owner=self.profile,name='私密')
        public=Playlist.objects.create(owner=self.profile,name='公开',is_public=True)
        song=Song.objects.create(uploader=self.profile,title='歌',audio='fixture.mp3',lyrics='正文'*100)
        PlaylistSong.objects.create(playlist=public,song=song)
        response=self.call(PlaylistListView,data={'summary':'1'},actor='other')
        self.assertEqual([row['id'] for row in response.data['playlists']],[public.id])
        self.assertEqual(response.data['playlists'][0]['songs'],[])
        self.assertEqual(response.data['playlists'][0]['song_count'],1)
        self.assertEqual(self.call(PlaylistDetailView,actor='other',playlist_id=private.id).status_code,404)
        detail=self.call(PlaylistDetailView,actor='other',playlist_id=public.id)
        self.assertNotIn('lyrics',detail.data['playlist']['songs'][0])
        self.assertEqual(self.call(PlaylistDetailView,'patch',{'name':'偷改'},actor='other',playlist_id=public.id).status_code,404)

    def test_playlist_reorder_and_copy_enforce_ownership_and_full_order(self):
        playlist=Playlist.objects.create(owner=self.profile,name='歌单',is_public=True)
        songs=[Song.objects.create(uploader=self.profile,title=str(i),audio=f'{i}.mp3') for i in range(3)]
        PlaylistSong.objects.bulk_create([PlaylistSong(playlist=playlist,song=s,position=i) for i,s in enumerate(songs)])
        ids=[row.id for row in reversed(songs)]
        self.assertEqual(self.call(PlaylistOrderView,'post',{'song_ids':ids},actor='other',playlist_id=playlist.id).status_code,404)
        self.assertEqual(self.call(PlaylistOrderView,'post',{'song_ids':ids[:2]},playlist_id=playlist.id).status_code,409)
        response=self.call(PlaylistOrderView,'post',{'song_ids':ids},playlist_id=playlist.id)
        self.assertEqual([row['id'] for row in response.data['playlist']['songs']],ids)
        copied=self.call(PlaylistCopyView,'post',actor='other',playlist_id=playlist.id)
        self.assertEqual(copied.status_code,201); self.assertFalse(copied.data['playlist']['is_public'])
        self.assertEqual(copied.data['playlist']['owner_id'],self.other.id)
        self.assertEqual([row['id'] for row in copied.data['playlist']['songs']],ids)

    def test_cinema_requires_login_and_filters_private_movies(self):
        public=self.movie(); private=self.movie(is_public=False)
        self.assertIn(self.call(MovieListView,actor='guest').status_code,(401,403))
        response=self.call(MovieListView,actor='other')
        self.assertEqual([r['id'] for r in response.data['movies']],[public.id])
        self.assertNotIn('source',response.data['movies'][0]); self.assertNotIn('description',response.data['movies'][0])
        self.assertEqual(self.call(MovieDetailView,actor='other',movie_id=private.id).status_code,404)
        self.assertEqual(self.call(MovieDetailView,actor='owner',movie_id=private.id).status_code,200)

    def test_movie_upload_url_and_extension_validation(self):
        for data in ({'title':'空'}, {'title':'坏链接','source_url':'javascript:alert(1)'}, {'title':'坏视频','video':SimpleUploadedFile('bad.html',b'bad',content_type='text/html')}):
            self.assertEqual(self.call(MovieListView,'post',data,format='multipart').status_code,400)
        response=self.call(MovieListView,'post',{'title':'外链电影','source_url':'https://media.example/a.mp4','cover':'https://images.example/c.jpg'})
        self.assertEqual(response.status_code,201); self.assertEqual(response.data['movie']['cover'],'https://images.example/c.jpg')

    def test_video_links_accept_non_mp4_and_store_explicit_protocol_for_signed_urls(self):
        for url,kind in [('https://media.example/master.m3u8','auto'),('https://media.example/video.mpd','dash'),('https://media.example/play?token=fixture','hls'),('https://media.example/video.flv','flv')]:
            result=self.call(MovieListView,'post',{'title':'网络视频','source_url':url,'source_type':kind})
            self.assertEqual(result.status_code,201); self.assertEqual(result.data['movie']['source_type'],kind)
            self.assertEqual(Movie.objects.get(pk=result.data['movie']['id']).source_url,url)
        invalid=self.call(MovieListView,'post',{'title':'错误类型','source_url':'https://media.example/a','source_type':'unsupported'})
        self.assertEqual(invalid.status_code,400)

    def test_video_protocol_edit_is_owner_only_and_visible_to_room(self):
        movie=self.movie()
        self.assertEqual(self.call(MovieDetailView,'patch',{'source_type':'dash'},actor='other',movie_id=movie.id).status_code,404)
        result=self.call(MovieDetailView,'patch',{'source_type':'hls'},movie_id=movie.id)
        self.assertEqual(result.data['movie']['source_type'],'hls')
        room=CinemaRoom.objects.create(owner=self.profile,name='HLS房间',movie=movie)
        CinemaMember.objects.create(room=room,user=self.profile)
        self.assertEqual(self.call(CinemaRoomDetailView,room_id=room.id).data['state']['movie']['source_type'],'hls')

    def test_replacing_uploaded_movie_cleans_old_video_and_resets_room(self):
        movie=Movie.objects.create(owner=self.profile,title='本地视频',video=SimpleUploadedFile('old.mp4',b'fixture',content_type='video/mp4'),duration=120)
        name=movie.video.name; storage=movie.video.storage
        room=CinemaRoom.objects.create(owner=self.profile,name='观看中',movie=movie,position=50,is_playing=True)
        MoviePreference.objects.create(user=self.profile,movie=movie,position=50,favorite=True)
        with self.captureOnCommitCallbacks(execute=True):
            result=self.call(MovieDetailView,'patch',{'source_url':'https://media.example/new.mp4'},movie_id=movie.id)
        self.assertEqual(result.status_code,200); self.assertFalse(storage.exists(name))
        movie.refresh_from_db(); room.refresh_from_db()
        self.assertEqual(movie.duration,0); self.assertFalse(room.is_playing); self.assertEqual(room.position,0)
        pref=MoviePreference.objects.get(movie=movie); self.assertEqual(pref.position,0); self.assertTrue(pref.favorite)

    def test_progress_favorites_and_invalid_positions_are_isolated(self):
        movie=self.movie()
        result=self.call(MoviePreferenceView,'post',{'position':23,'favorite':True,'played':True},actor='other',movie_id=movie.id)
        self.assertEqual(result.status_code,200)
        self.assertTrue(self.call(MovieDetailView,actor='other',movie_id=movie.id).data['preference']['favorite'])
        self.assertEqual(self.call(MovieDetailView,movie_id=movie.id).data['preference']['position'],0)
        for value in ('NaN', -1, 9999, True):
            self.assertEqual(self.call(MoviePreferenceView,'post',{'position':value},movie_id=movie.id).status_code,400)

    def test_room_membership_permissions_and_stale_control(self):
        room=self.room()
        self.assertEqual(self.call(CinemaRoomDetailView,actor='other',room_id=room.id).status_code,404)
        self.call(CinemaRoomJoinView,'post',actor='other',room_id=room.id)
        self.assertEqual(self.call(CinemaRoomControlView,'post',{'action':'play','revision':1},actor='other',room_id=room.id).status_code,403)
        response=self.call(CinemaRoomControlView,'post',{'action':'play','revision':1},room_id=room.id)
        self.assertEqual(response.status_code,200); self.assertTrue(response.data['state']['is_playing'])
        response=self.call(CinemaRoomControlView,'post',{'action':'pause','revision':1},room_id=room.id)
        self.assertEqual(response.status_code,409); self.assertEqual(response.data['state']['revision'],2)
        enabled=self.call(CinemaRoomControlView,'post',{'action':'permissions','revision':2,'allow_control':True},room_id=room.id)
        self.assertEqual(enabled.status_code,200)
        self.assertEqual(self.call(CinemaRoomControlView,'post',{'action':'seek','revision':3,'position':42},actor='other',room_id=room.id).status_code,200)

    def test_room_clock_rate_and_pause_use_server_time(self):
        room=self.room(is_playing=True,position=10,position_updated_at=now()-timedelta(seconds=5),playback_rate=1.5)
        response=self.call(CinemaRoomDetailView,room_id=room.id)
        self.assertGreaterEqual(response.data['state']['position'],17.5)
        self.call(CinemaRoomControlView,'post',{'action':'pause','revision':1},room_id=room.id)
        room.refresh_from_db(); self.assertFalse(room.is_playing); self.assertGreaterEqual(room.position,17.5)

    def test_room_poll_omits_unchanged_metadata_and_admin_edits_invalidate_it(self):
        room=self.room()
        response=self.call(CinemaRoomDetailView,data={'since':room.revision},room_id=room.id)
        self.assertNotIn('movie',response.data['state']); self.assertEqual(response.data['state']['movie_id'],room.movie_id)
        room.movie.title='后台更新片名'; room.movie.save()
        response=self.call(CinemaRoomDetailView,data={'since':room.revision},room_id=room.id)
        self.assertEqual(response.data['state']['movie']['title'],'后台更新片名')

    def test_room_message_dedup_cursor_and_presence(self):
        room=self.room(); key=str(uuid.uuid4())
        for _ in range(2):
            self.assertEqual(self.call(CinemaMessagesView,'post',{'request_id':key,'text':'一起看🍿'},room_id=room.id).status_code,200)
        self.assertEqual(CinemaMessage.objects.count(),1)
        self.call(CinemaRoomJoinView,'post',actor='other',room_id=room.id)
        self.assertEqual(self.call(CinemaMessagesView,'post',{'request_id':key,'text':'冲突'},actor='other',room_id=room.id).status_code,409)
        response=self.call(CinemaRoomDetailView,data={'after_id':CinemaMessage.objects.first().id},room_id=room.id)
        self.assertEqual(response.data['messages'],[]); self.assertEqual(len(response.data['members']),2)

    @patch('web.views.cinema.resolve_playback_page')
    def test_webpage_playback_resolves_lazily_without_overwriting_original(self, resolve):
        movie=self.movie(source_type='page')
        movie.source_url='https://zhuiying5.cc/play/fixture.html'; movie.save()
        resolve.return_value={'source':'https://cdn.example/live.m3u8?sign=fresh','source_type':'hls','page_url':movie.source_url}
        response=self.call(MoviePlaybackView,movie_id=movie.id)
        self.assertEqual(response.status_code,200); self.assertEqual(response.data['playback']['source_type'],'hls')
        movie.refresh_from_db(); self.assertEqual(movie.source_url,'https://zhuiying5.cc/play/fixture.html')
        movie.is_public=False; movie.save(); resolve.reset_mock()
        self.assertEqual(self.call(MoviePlaybackView,actor='other',movie_id=movie.id).status_code,404)
        resolve.assert_not_called()
        resolve.side_effect=RemoteMediaError('原站片源暂不可用')
        response=self.call(MoviePlaybackView,movie_id=movie.id)
        self.assertEqual(response.status_code,422); self.assertIn('原站',response.data['result'])

    @patch('web.views.cinema.resolve_playback_page')
    def test_native_playback_does_not_scrape_and_preview_never_creates_movie(self, resolve):
        movie=self.movie()
        self.assertEqual(self.call(MoviePlaybackView,movie_id=movie.id).data['playback']['source'],movie.source_url)
        resolve.assert_not_called()
        resolve.return_value={'source':'https://cdn.example/a.m3u8','source_type':'hls'}
        response=self.call(MovieResolveView,'post',{'url':'https://example.com/play/fixture.html'})
        self.assertEqual(response.status_code,200); self.assertEqual(Movie.objects.count(),1)
        self.assertIn(self.call(MovieResolveView,'post',{'url':'https://example.com'},actor='guest').status_code,(401,403))
        response=self.call(MovieListView,'post',{'title':'网页片源','source_url':'https://example.com/play/a.html','source_type':'page'})
        self.assertEqual(response.status_code,201)

    def test_chat_acknowledges_original_message_and_history_is_scoped(self):
        room=self.room(); key=str(uuid.uuid4())
        first=self.call(CinemaMessagesView,'post',{'request_id':key,'text':'已发送'},room_id=room.id)
        retry=self.call(CinemaMessagesView,'post',{'request_id':key,'text':'重试内容不同'},room_id=room.id)
        self.assertEqual(first.data['message'],retry.data['message']); self.assertEqual(CinemaMessage.objects.count(),1)
        for index in range(55): CinemaMessage.objects.create(room=room,user=self.profile,text=f'历史 {index}')
        response=self.call(CinemaMessagesView,room_id=room.id)
        self.assertEqual(len(response.data['messages']),50); self.assertTrue(response.data['has_more'])
        before=response.data['messages'][0]['id']
        response=self.call(CinemaMessagesView,data={'before_id':before},room_id=room.id)
        self.assertEqual(len(response.data['messages']),6); self.assertFalse(response.data['has_more'])
        self.assertEqual(self.call(CinemaMessagesView,actor='other',room_id=room.id).status_code,404)
        self.assertEqual(self.call(CinemaMessagesView,data={'before_id':'bad'},room_id=room.id).status_code,400)

    def test_private_movie_never_leaks_via_room_and_removal_preserves_other_movies(self):
        room=self.room(); movie=room.movie
        self.call(CinemaRoomJoinView,'post',actor='other',room_id=room.id)
        self.assertEqual(self.call(MovieDetailView,'patch',{'is_public':False},actor='other',movie_id=movie.id).status_code,404)
        self.call(MovieDetailView,'patch',{'is_public':False},movie_id=movie.id)
        state=self.call(CinemaRoomDetailView,actor='other',room_id=room.id).data['state']
        self.assertIsNone(state['movie']); self.assertFalse(state['is_playing'])
        self.assertEqual(self.call(CinemaRoomDetailView,'delete',actor='other',room_id=room.id).status_code,403)
        self.assertEqual(self.call(CinemaRoomDetailView,'delete',room_id=room.id).status_code,200)
        self.assertTrue(Movie.objects.filter(pk=movie.pk).exists())

    def test_bilibili_missing_initial_state_uses_same_extractor_api(self):
        ydl=Mock(); ydl.extract_info.side_effect=Exception('Unable to extract initial state')
        extractor=ydl.get_info_extractor.return_value
        extractor._download_json.return_value={'code':0,'data':{'title':'标题','cid':12,'duration':30,'owner':{'name':'作者'}}}
        extractor._download_playinfo.return_value={'dash':{}}
        extractor.extract_formats.return_value=[{'url':'https://media.example/audio.m4a','vcodec':'none'}]
        result=extract_video_info(ydl,'https://www.bilibili.com/video/BV19hH66fEWP/')
        self.assertEqual(result['title'],'标题'); self.assertEqual(len(result['formats']),1)
        self.assertEqual(extractor._download_playinfo.call_args.args[:2],('BV19hH66fEWP',12))
        extractor._download_json.return_value={'code':-101}
        with self.assertRaisesRegex(ValueError,'登录'):
            extract_video_info(ydl,'https://www.bilibili.com/video/BV19hH66fEWP/')
        ydl.extract_info.side_effect=Exception('HTTP Error 403')
        with self.assertRaisesRegex(Exception,'403'):
            extract_video_info(ydl,'https://www.bilibili.com/video/BV19hH66fEWP/')

    def test_import_diagnostics_distinguish_network_and_extractor(self):
        for text, code in [('域名无法解析','DNS'),('Unable to extract initial state','EXTRACTOR'),('HTTP Error 412','RISK_CONTROL'),('Requested format is not available','FORMAT')]:
            self.assertEqual(import_error_code(Exception(text)),code)

    def test_model_and_admin_style_replacement_cleans_old_files_after_commit(self):
        self.profile.photo.save('old.png',png())
        old=self.profile.photo.name; storage=self.profile.photo.storage
        with self.captureOnCommitCallbacks(execute=True):
            self.profile.photo=png(); self.profile.save()
            self.assertTrue(storage.exists(old))
        self.assertFalse(storage.exists(old)); self.assertTrue(storage.exists(self.profile.photo.name))
        current=self.profile.photo.name
        with self.captureOnCommitCallbacks(execute=True):
            self.profile.profile='仅修改文字'; self.profile.save(update_fields=['profile'])
        self.assertTrue(storage.exists(current))

    def test_failed_transaction_does_not_delete_original_file(self):
        self.profile.photo.save('old.png',png())
        old=self.profile.photo.name; storage=self.profile.photo.storage
        with self.captureOnCommitCallbacks(execute=True):
            with self.assertRaises(RuntimeError):
                with transaction.atomic():
                    self.profile.photo=png(); self.profile.save()
                    raise RuntimeError('rollback fixture')
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.photo.name,old); self.assertTrue(storage.exists(old))

    def test_cleanup_keeps_cross_model_shared_files_until_last_reference_replaced(self):
        blog=Blog.objects.create(author=self.profile,title='封面',content='正文',cover_photo=png())
        path=blog.cover_photo.name; storage=blog.cover_photo.storage
        song=Song.objects.create(uploader=self.profile,title='共享封面',audio='music/audio/fixture.mp3',cover=path)
        with self.captureOnCommitCallbacks(execute=True):
            blog.cover_photo='https://images.example/new.png'; blog.save()
        self.assertTrue(storage.exists(path))
        with self.captureOnCommitCallbacks(execute=True):
            song.cover='https://images.example/song.png'; song.save()
        self.assertFalse(storage.exists(path))

    def test_edit_adopts_and_deletes_redundant_legacy_upload(self):
        from django.core.files.storage import default_storage
        path=default_storage.save(f'blog/content/{self.user.id}_{uuid.uuid4().hex}.png',png())
        blog=Blog.objects.create(author=self.profile,title='旧文章',content=f'![旧图](/media/{path})')
        self.assertFalse(BlogImage.objects.filter(file=path).exists())
        with self.captureOnCommitCallbacks(execute=True):
            blog.content='删除旧图片后'; blog.save()
        self.assertFalse(default_storage.exists(path))

    def test_external_url_change_never_deletes_remote_content(self):
        blog=Blog.objects.create(author=self.profile,title='外链',content='![图](https://images.example/body.jpg)',cover_photo='https://images.example/old.jpg')
        with patch('django.core.files.storage.default_storage.delete') as deleting:
            with self.captureOnCommitCallbacks(execute=True):
                blog.cover_photo='https://images.example/new.jpg'; blog.save()
            deleting.assert_not_called()

    def test_owner_cascade_deletion_cleans_legacy_files_without_creating_dangling_rows(self):
        from django.core.files.storage import default_storage
        name=default_storage.save(f'blog/content/{self.user.id}_{uuid.uuid4().hex}.png',png())
        Blog.objects.create(author=self.profile,title='待删除',content=f'![旧图](/media/{name})')
        with self.captureOnCommitCallbacks(execute=True):
            self.user.delete()
        self.assertFalse(default_storage.exists(name)); self.assertEqual(BlogImage.objects.count(),0)

    def test_bilibili_cdn_ports_are_only_allowed_for_media_and_still_reject_private_addresses(self):
        from web.services.remote_media import public_target, RemoteMediaError
        url='https://xy-public.mcdn.bilivideo.cn:8082/audio.m4a'
        with self.assertRaises(RemoteMediaError):
            public_target(url,resolve=False)
        self.assertEqual(public_target(url,resolve=False,media_ports=True)[2],8082)
        for unsafe in ('https://evil.example:8082/audio','https://bilivideo.cn.evil.example:8082/audio','https://127.0.0.1:8082/audio'):
            with self.assertRaises(RemoteMediaError):
                public_target(unsafe,resolve=False,media_ports=True)
        with patch('web.services.remote_media.socket.getaddrinfo',return_value=[(2,1,6,'',('127.0.0.1',8082))]):
            with self.assertRaises(RemoteMediaError):
                public_target(url,media_ports=True)

    def test_replaced_tags_remove_only_unused_previous_tags(self):
        first=Blog.objects.create(author=self.profile,title='一',content='正文')
        second=Blog.objects.create(author=self.profile,title='二',content='正文')
        old=Tag.objects.create(name='旧标签'); shared=Tag.objects.create(name='共用标签'); spare=Tag.objects.create(name='备用标签')
        first.tags.set([old,shared]); second.tags.add(shared)
        with self.captureOnCommitCallbacks(execute=True):
            first.tags.clear()
        self.assertFalse(Tag.objects.filter(pk=old.pk).exists()); self.assertTrue(Tag.objects.filter(pk=shared.pk).exists())
        self.assertTrue(Tag.objects.filter(pk=spare.pk).exists())
