from web.views.cinema import MovieListView, MovieDetailView, MoviePreferenceView, MoviePlaybackView, MovieResolveView, CinemaRoomListView, CinemaRoomDetailView, CinemaRoomJoinView, CinemaRoomControlView, CinemaMessagesView
from web.views.music import SongShareView, PlaylistOrderView, PlaylistCopyView
from django.urls import path, re_path
from web.views.vocabulary import VocabularyCatalogView, VocabularyWordListView, VocabularyRoomListView, VocabularyJoinView, VocabularyRoomDetailView, VocabularyControlView, VocabularyAnswerView

from web.views.blog.blog.create_blog import CreateBlogView
from web.views.blog.blog.get_blog_detail import GetBlogDetailView
from web.views.blog.blog.get_my_list import GetMyListView
from web.views.blog.blog.remove_blog import RemoveBlogView
from web.views.blog.blog.update_blog import UpdateBlogView
from web.views.blog.blog.visibility import BlogVisibilityView
from web.views.remote_images import ImageFromURLView
from web.views.media_imports import MediaImportListView, MediaImportDetailView
from web.views.blog.get_all_blog import GetAllBlogsView
from web.views.create.character.create import CreateCharacterView
from web.views.create.character.get_list import GetListCharacterView
from web.views.create.character.get_single import GetSingleCharacterView
from web.views.create.character.remove import RemoveCharacterView
from web.views.create.character.update import UpdateCharacterView
from web.views.create.character.voice.clone_voice.clone_voice import CloneVoiceView
from web.views.create.character.voice.get_list import GetVoiceListView
from web.views.friend.get_list import GetListFriendView
from web.views.friend.get_or_create import GetOrCreateFriendView
from web.views.friend.message.asr.asr import ASRView
from web.views.friend.message.chat.chat import MessageChatView
from web.views.friend.message.get_history import GetHistoryView
from web.views.friend.message.speech import FriendSpeechView
from web.views.friend.voice_call import (FriendVoiceCallCollectionView, FriendVoiceSDPView,
    FriendVoiceCallTurnsView, FriendVoiceCallDetailView, FriendVoiceCallEndView)
from web.views.friend.remove import RemoveFriendsView
from web.views.homepage.index import HomePageIndexView
from web.views.index import index
from web.views.user.account.get_user_info import GetUserInfoView
from web.views.user.account.gitee import GiteeBindingView, GiteeCallbackView, GiteeStartView
from web.views.user.account.login import LoginView
from web.views.user.account.logout import LogoutView
from web.views.user.account.qq import QQBindingView, QQCallbackView, QQStartView
from web.views.user.account.refresh_token import RefreshTokenView
from web.views.user.account.register import RegisterView
from web.views.user.profile.update import UpdateProfileView
from web.views.music import PlaylistDetailView, PlaylistListView, PlaylistSongsView, SongDetailView, SongListView, SongPlayView
from web.views.listening import ListeningRoomListView, ListeningRoomDetailView, ListeningRoomJoinView, ListeningRoomControlView
from web.views.blog.upload_image import BlogImageUploadView
from web.views.multi_agent import MultiAgentRoomListView, MultiAgentRoomDetailView, MultiAgentMessageView, MultiAgentConnectionTestView, MultiAgentRunControlView
from web.views.chat_room import ChatRoomListView, ChatRoomDetailView, ChatRoomJoinView, ChatRoomMessagesView

urlpatterns = [
    path('api/vocabulary/catalog/', VocabularyCatalogView.as_view()),
    path('api/vocabulary/words/', VocabularyWordListView.as_view()),
    path('api/vocabulary/rooms/', VocabularyRoomListView.as_view()),
    path('api/vocabulary/rooms/join/', VocabularyJoinView.as_view()),
    path('api/vocabulary/rooms/<int:room_id>/', VocabularyRoomDetailView.as_view()),
    path('api/vocabulary/rooms/<int:room_id>/control/', VocabularyControlView.as_view()),
    path('api/vocabulary/rooms/<int:room_id>/answers/', VocabularyAnswerView.as_view()),
    path('api/cinema/movies/', MovieListView.as_view()),
    path('api/cinema/resolve/', MovieResolveView.as_view()),
    path('api/cinema/movies/<int:movie_id>/playback/', MoviePlaybackView.as_view()),
    path('api/cinema/movies/<int:movie_id>/', MovieDetailView.as_view()),
    path('api/cinema/movies/<int:movie_id>/preference/', MoviePreferenceView.as_view()),
    path('api/cinema/rooms/', CinemaRoomListView.as_view()),
    path('api/cinema/rooms/<int:room_id>/', CinemaRoomDetailView.as_view()),
    path('api/cinema/rooms/<int:room_id>/join/', CinemaRoomJoinView.as_view()),
    path('api/cinema/rooms/<int:room_id>/control/', CinemaRoomControlView.as_view()),
    path('api/cinema/rooms/<int:room_id>/messages/', CinemaMessagesView.as_view()),
    path('api/music/share/<int:song_id>/', SongShareView.as_view()),
    path('api/music/playlists/<int:playlist_id>/order/', PlaylistOrderView.as_view()),
    path('api/music/playlists/<int:playlist_id>/copy/', PlaylistCopyView.as_view()),
    path('api/media/image-from-url/', ImageFromURLView.as_view()),
    path('api/music/imports/', MediaImportListView.as_view()),
    path('api/music/imports/<uuid:job_id>/', MediaImportDetailView.as_view()),
    path('api/user/account/login/', LoginView.as_view()),
    path('api/user/account/logout/', LogoutView.as_view()),
    path('api/user/account/register/', RegisterView.as_view()),
    path('api/user/account/refresh_token/', RefreshTokenView.as_view()),
    path('api/user/account/get_user_info/', GetUserInfoView.as_view()),
    path('api/user/account/gitee/start/', GiteeStartView.as_view(), name='gitee-oauth-start'),
    path('api/user/account/gitee/callback/', GiteeCallbackView.as_view(), name='gitee-oauth-callback'),
    path('api/user/account/gitee/binding/', GiteeBindingView.as_view(), name='gitee-oauth-binding'),
    path('api/user/account/qq/start/', QQStartView.as_view(), name='qq-oauth-start'),
    path('api/user/account/qq/callback', QQCallbackView.as_view(), name='qq-oauth-callback'),
    path('api/user/account/qq/binding/', QQBindingView.as_view(), name='qq-oauth-binding'),

    path('api/user/profile/update/', UpdateProfileView.as_view() ),
    path('api/create/character/create/', CreateCharacterView.as_view()),
    path('api/create/character/update/', UpdateCharacterView.as_view() ),
    path('api/create/character/remove/', RemoveCharacterView.as_view()),
    path('api/create/character/get_single/', GetSingleCharacterView.as_view()),
    path('api/create/character/get_list/', GetListCharacterView.as_view()),
    path('api/create/character/voice/get_list/',GetVoiceListView.as_view()),
    path('api/create/character/voice/clone_voice/', CloneVoiceView.as_view()),


    path('api/homepage/index/',HomePageIndexView.as_view()),
    path('api/friend/get_list/',GetListFriendView.as_view()),
    path('api/friend/get_or_create/',GetOrCreateFriendView.as_view()),
    path('api/friend/remove/',RemoveFriendsView.as_view()),

    #对话模块
    path('api/friend/message/chat/', MessageChatView.as_view()),
    path('api/friend/message/get_history/',GetHistoryView.as_view()),
    path('api/friend/message/<int:message_id>/speech/', FriendSpeechView.as_view()),
    path('api/friend/voice-calls/', FriendVoiceCallCollectionView.as_view()),
    path('api/friend/voice-calls/<int:call_id>/sdp/', FriendVoiceSDPView.as_view()),
    path('api/friend/voice-calls/<int:call_id>/turns/', FriendVoiceCallTurnsView.as_view()),
    path('api/friend/voice-calls/<int:call_id>/end/', FriendVoiceCallEndView.as_view()),
    path('api/friend/voice-calls/<int:call_id>/', FriendVoiceCallDetailView.as_view()),

    #语音模块
    path('api/friend/message/asr/asr/',ASRView.as_view()),

    #博客系统模块
    path('api/blog/create/', CreateBlogView.as_view()),
    path('api/blog/upload-image/', BlogImageUploadView.as_view()),
    path('api/blog/my_list/',GetMyListView.as_view()),
    path('api/blog/update/',UpdateBlogView.as_view()),
    path('api/blog/visibility/', BlogVisibilityView.as_view()),
    path('api/blog/remove/',RemoveBlogView.as_view()),
    path('api/blog/list/',GetAllBlogsView.as_view()),
    path("api/blog/detail/<int:blog_id>/", GetBlogDetailView.as_view()),
    # 音乐模块
    path('api/music/songs/', SongListView.as_view()),
    path('api/music/songs/<int:song_id>/', SongDetailView.as_view()),
    path('api/music/songs/<int:song_id>/play/', SongPlayView.as_view()),
    path('api/music/playlists/', PlaylistListView.as_view()),
    path('api/music/playlists/<int:playlist_id>/', PlaylistDetailView.as_view()),
    path('api/music/playlists/<int:playlist_id>/songs/', PlaylistSongsView.as_view()),
    path('api/music/playlists/<int:playlist_id>/songs/<int:song_id>/', PlaylistSongsView.as_view()),
    path('api/music/rooms/', ListeningRoomListView.as_view()),
    path('api/music/rooms/<int:room_id>/', ListeningRoomDetailView.as_view()),
    path('api/music/rooms/<int:room_id>/join/', ListeningRoomJoinView.as_view()),
    path('api/music/rooms/<int:room_id>/control/', ListeningRoomControlView.as_view()),
    path('api/multi-agent/rooms/', MultiAgentRoomListView.as_view()),
    path('api/multi-agent/test-connection/', MultiAgentConnectionTestView.as_view()),
    path('api/multi-agent/rooms/<int:room_id>/', MultiAgentRoomDetailView.as_view()),
    path('api/multi-agent/rooms/<int:room_id>/messages/', MultiAgentMessageView.as_view()),
    path('api/multi-agent/rooms/<int:room_id>/control/', MultiAgentRunControlView.as_view()),
    path('api/chat/rooms/', ChatRoomListView.as_view()),
    path('api/chat/rooms/<int:room_id>/join/', ChatRoomJoinView.as_view()),
    path('api/chat/rooms/<int:room_id>/', ChatRoomDetailView.as_view()),
    path('api/chat/rooms/<int:room_id>/messages/', ChatRoomMessagesView.as_view()),
    path('', index),
    re_path(r'^(?!media/|static/|assets/).*$', index)
]
