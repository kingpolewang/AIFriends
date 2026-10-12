# 1. 导入Django的后台管理模块
from django.contrib import admin

from web.models.blog import Blog, Tag
# 2. 导入你的自定义模型
from web.models.character import Character, Voice
from web.models.friend import Friend, Message, SystemPrompt
from web.models.user import UserProfile
from web.models.collaboration import ChatRoom, ChatRoomMember, ChatRoomMessage, MultiAgentMessage, MultiAgentParticipant, MultiAgentRoom
from web.models.music import Playlist, PlaylistSong, Song
from web.models.listening import ListeningEntry, ListeningMember, ListeningRoom


@admin.register(ListeningRoom)
class ListeningRoomAdmin(admin.ModelAdmin):
    list_display = ('name', 'owner', 'mode', 'is_playing', 'updated_at')
    search_fields = ('name', 'owner__user__username')
    list_filter = ('mode', 'is_playing')
    readonly_fields = ('revision', 'position', 'position_updated_at', 'current_entry', 'is_playing')


@admin.register(ListeningEntry)
class ListeningEntryAdmin(admin.ModelAdmin):
    list_display = ('room', 'song', 'requested_by', 'position')
    raw_id_fields = ('room', 'song', 'requested_by')


@admin.register(ListeningMember)
class ListeningMemberAdmin(admin.ModelAdmin):
    list_display = ('room', 'user', 'last_seen_at')
    raw_id_fields = ('room', 'user')

# Register your models here.
# 4. 用装饰器方式注册UserProfile模型
@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    # 5. 设置user字段为   raw_id_fields--(输入框搜索)
    raw_id_fields = ('user',)    # 逗号不能删 - 因为要创建元组(tuple)
    list_display = ('user', 'can_configure_multi_agent', 'theme_style', 'font_family')
    list_filter = ('can_configure_multi_agent', 'theme_style')

@admin.register(Character)      #把Character模型注册到Django后台
class CharacterAdmin(admin.ModelAdmin): #定义Character模型的管理配置类
    raw_id_fields = ('author','voice')     # raw_id_fields让author字段用输入框而不是下拉框显示

#Voice中没有外键，直接添加
admin.site.register(Voice)

@admin.register(Friend)
class FriendAdmin(admin.ModelAdmin):
    raw_id_fields = ('me','character',)
@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    search_fields = ('name',)
@admin.register(Blog)
class BlogAdmin(admin.ModelAdmin):
    raw_id_fields = ('author',)
    autocomplete_fields = ('tags',)

@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    raw_id_fields = ('friend',)

# 简单注册 - 使用默认的展示方式
admin.site.register(SystemPrompt)
@admin.register(MultiAgentRoom)
class MultiAgentRoomAdmin(admin.ModelAdmin):
    list_display = ('name', 'owner', 'model_name', 'agent_count', 'flow_mode', 'turn_order', 'updated_at')
    search_fields = ('name', 'topic', 'owner__user__username')
    list_filter = ('model_name', 'flow_mode', 'turn_order', 'is_active')
    raw_id_fields = ('owner',)


@admin.register(MultiAgentParticipant)
class MultiAgentParticipantAdmin(admin.ModelAdmin):
    list_display = ('display_name', 'room', 'model_name', 'order_number', 'enabled')
    search_fields = ('display_name', 'room__name')
    list_filter = ('enabled',)
    raw_id_fields = ('room', 'character')


@admin.register(MultiAgentMessage)
class MultiAgentMessageAdmin(admin.ModelAdmin):
    list_display = ('room', 'speaker_name', 'speaker_type', 'turn_number', 'created_at')
    search_fields = ('room__name', 'speaker_name', 'content')
    list_filter = ('speaker_type', 'created_at')
    raw_id_fields = ('room', 'participant')


@admin.register(ChatRoom)
class ChatRoomAdmin(admin.ModelAdmin):
    list_display = ('name', 'owner', 'is_public', 'member_count', 'last_message_at')
    search_fields = ('name', 'description', 'owner__user__username')
    list_filter = ('is_public',)
    raw_id_fields = ('owner',)

    @admin.display(description='成员数')
    def member_count(self, obj):
        return obj.members.count()


@admin.register(ChatRoomMember)
class ChatRoomMemberAdmin(admin.ModelAdmin):
    list_display = ('room', 'user', 'nickname', 'joined_at', 'last_read_at')
    search_fields = ('room__name', 'user__user__username', 'nickname')
    raw_id_fields = ('room', 'user')


@admin.register(ChatRoomMessage)
class ChatRoomMessageAdmin(admin.ModelAdmin):
    list_display = ('room', 'sender', 'message_type', 'created_at')
    search_fields = ('room__name', 'sender__user__username', 'content')
    list_filter = ('message_type', 'created_at')
    raw_id_fields = ('room', 'sender')

@admin.register(Song)
class SongAdmin(admin.ModelAdmin):
    list_display = ('title', 'artist', 'uploader', 'genre', 'play_count', 'created_at')
    search_fields = ('title', 'artist', 'album', 'lyrics', 'uploader__user__username')
    list_filter = ('genre', 'created_at')
    raw_id_fields = ('uploader',)


@admin.register(Playlist)
class PlaylistAdmin(admin.ModelAdmin):
    list_display = ('name', 'owner', 'is_public', 'updated_at')
    search_fields = ('name', 'description', 'owner__user__username')
    raw_id_fields = ('owner',)


@admin.register(PlaylistSong)
class PlaylistSongAdmin(admin.ModelAdmin):
    list_display = ('playlist', 'song', 'position', 'added_at')
    raw_id_fields = ('playlist', 'song')
