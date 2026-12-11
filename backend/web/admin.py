# 1. 导入Django的后台管理模块
from django.contrib import admin
from django import forms
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Count, F
from django.utils.timezone import now

from web.models.blog import Blog, Tag
# 2. 导入你的自定义模型
from web.models.character import Character, Voice
from web.models.friend import Friend, Message, SystemPrompt, VoiceCall
from web.models.user import UserProfile
from web.models.collaboration import ChatRoom, ChatRoomMember, ChatRoomMessage, MultiAgentMessage, MultiAgentParticipant, MultiAgentRoom, MultiAgentRun
from web.models.music import Playlist, PlaylistSong, Song
from web.models.media_import import MediaImportJob
from web.services.import_inputs import discard_inputs
from web.models.listening import ListeningEntry, ListeningMember, ListeningRoom
from web.services.ai_sse import AIServiceError, completion_url, normalize_api_key, resolve_credentials


admin.site.site_header = 'AgentSpace 网站管理'
admin.site.site_title = 'AgentSpace 管理后台'
admin.site.index_title = '用户、内容与社区管理'


class ContentAdmin(admin.ModelAdmin):
    list_per_page = 30
    show_full_result_count = False
    save_on_top = True


@admin.register(MediaImportJob)
class MediaImportJobAdmin(ContentAdmin):
    list_display = ('id', 'owner', 'title', 'status', 'progress', 'error_code', 'extractor_version', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('title', 'owner__user__username')
    list_select_related = ('owner__user',)
    actions = ['cancel_jobs']

    def has_add_permission(self, request):
        return False

    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in self.model._meta.fields)

    @admin.action(description='取消所选处理中视频导入任务')
    def cancel_jobs(self, request, queryset):
        active = queryset.filter(status__in=['queued', 'analyzing', 'downloading', 'converting'])
        ids = list(active.values_list('id', flat=True))
        count = active.update(
            status='cancelled', cancel_requested=True, message='管理员已取消任务', finished_at=now(), updated_at=now())
        for key in ids:
            transaction.on_commit(lambda job_id=key: discard_inputs(job_id))
        self.message_user(request, f'已取消 {count} 个任务')


class UpdatedContentAdmin(ContentAdmin):
    def save_model(self, request, obj, form, change):
        field = 'update_time' if hasattr(obj, 'update_time') else 'updated_at'
        setattr(obj, field, now())
        super().save_model(request, obj, form, change)


def _touch_listening_rooms(ids):
    ListeningRoom.objects.filter(pk__in=ids).update(revision=F('revision') + 1, updated_at=now())


class PlaylistSongInline(admin.TabularInline):
    model = PlaylistSong
    raw_id_fields = ('song',)
    fields = ('song', 'position')
    extra = 0
    show_change_link = True


class MultiAgentParticipantForm(forms.ModelForm):
    api_key = forms.CharField(label='API Key', required=False, widget=forms.PasswordInput(render_value=False),
        help_text='留空保留已保存的密钥；勾选使用系统 API 并保存会清除自定义配置。')

    class Meta:
        model = MultiAgentParticipant
        fields = '__all__'

    def clean(self):
        values = super().clean()
        room = values.get('room') or (self.instance.room if self.instance.pk else None)
        if room and room.runs.filter(status__in=('running', 'paused'), lease_expires_at__gt=now()).exists():
            raise forms.ValidationError('请先在讨论记录中打断本轮讨论，再修改 Agent 配置。')
        if values.get('use_system_api'):
            values.update(api_base='', api_key='')
            return values
        try:
            key = normalize_api_key(values.get('api_key')) or (self.instance.api_key if self.instance.pk else '')
            base = str(values.get('api_base') or '').strip()
            base, key, _ = resolve_credentials(base, key, False)
            values.update(api_base=completion_url(base), api_key=key)
        except AIServiceError as exc:
            raise forms.ValidationError(str(exc)) from None
        return values


class MultiAgentParticipantInline(admin.StackedInline):
    model = MultiAgentParticipant
    form = MultiAgentParticipantForm
    raw_id_fields = ('character',)
    extra = 0
    max_num = 8
    show_change_link = True
    fieldsets = (
        ('角色与发言顺序', {'fields': (('display_name', 'order_number', 'enabled'), ('character', 'model_name'))}),
        ('独立 API 与提示词', {'classes': ('collapse',), 'fields': ('use_system_api', 'api_base', 'api_key', 'system_prompt')}),
    )

    def has_delete_permission(self, request, obj=None):
        if obj and obj.runs.filter(status__in=('running', 'paused'), lease_expires_at__gt=now()).exists():
            return False
        return super().has_delete_permission(request, obj)


class ChatRoomMemberInline(admin.TabularInline):
    model = ChatRoomMember
    raw_id_fields = ('user',)
    fields = ('user', 'nickname', 'joined_at', 'last_seen_at')
    readonly_fields = ('joined_at', 'last_seen_at')
    extra = 0
    show_change_link = True


class ListeningEntryInline(admin.TabularInline):
    model = ListeningEntry
    fields = ('song', 'requested_by', 'position')
    raw_id_fields = ('song', 'requested_by')
    extra = 0


MULTI_AGENT_HELP = '允许使用多 Agent 对话，并创建、配置自己的房间。后台工作人员默认拥有该权限。'


class MultiAgentProfileForm(forms.ModelForm):
    class Meta:
        model = UserProfile
        fields = '__all__'
        labels = {'can_configure_multi_agent': '允许使用和配置多 Agent 对话'}
        help_texts = {'can_configure_multi_agent': MULTI_AGENT_HELP}


class ProfileAdminForm(MultiAgentProfileForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['theme_style'].choices = list(enumerate(('简约现代', '科技未来', '二次元动漫', '高级商务', '自然治愈', '复古像素'), 1))
        fonts = ['Noto Sans SC', 'Noto Serif SC', 'LXGW WenKai', 'ZCOOL XiaoWei', 'ZCOOL KuaiLe', 'Ma Shan Zheng', 'Long Cang', 'Liu Jian Mao Cao']
        if self.instance.font_family and self.instance.font_family not in fonts:
            fonts.append(self.instance.font_family)
        self.fields['font_family'] = forms.ChoiceField(label='网站字体', choices=[(font, font) for font in fonts])
        self.fields['background_opacity'] = forms.IntegerField(label='背景显示强度（%）', min_value=10, max_value=90)


def _set_multi_agent_access(modeladmin, request, queryset, enabled):
    changed = 0
    with transaction.atomic():
        for selected in queryset:
            profile, _ = UserProfile.objects.get_or_create(user=selected) if queryset.model is User else (selected, False)
            if profile.can_configure_multi_agent == enabled:
                continue
            profile.can_configure_multi_agent = enabled
            profile.update_time = now()
            profile.save(update_fields=['can_configure_multi_agent', 'update_time'])
            modeladmin.log_change(request, selected, '授权多 Agent 对话' if enabled else '撤销多 Agent 对话授权')
            changed += 1
    message = f'已为 {changed} 个账号授权多 Agent 对话' if enabled else f'已撤销 {changed} 个账号的显式授权；后台工作人员仍拥有默认权限'
    modeladmin.message_user(request, message)


@admin.action(description='授权所选用户使用多 Agent 对话', permissions=['multi_agent_grant'])
def grant_multi_agent(modeladmin, request, queryset):
    _set_multi_agent_access(modeladmin, request, queryset, True)


@admin.action(description='撤销所选用户的多 Agent 授权', permissions=['multi_agent_grant'])
def revoke_multi_agent(modeladmin, request, queryset):
    _set_multi_agent_access(modeladmin, request, queryset, False)


class MultiAgentPermissionInline(admin.StackedInline):
    model = UserProfile
    form = MultiAgentProfileForm
    fields = ('can_configure_multi_agent',)
    verbose_name_plural = '多 Agent 对话权限'
    can_delete = False
    extra = 0
    max_num = 1

    def get_extra(self, request, obj=None, **kwargs):
        return 1 if obj and not UserProfile.objects.filter(user=obj).exists() else 0


class CommunityUserAdmin(UserAdmin):
    inlines = (MultiAgentPermissionInline,)
    list_display = (*UserAdmin.list_display, 'multi_agent_access')
    list_filter = (*UserAdmin.list_filter, 'userprofile__can_configure_multi_agent')
    actions = (*UserAdmin.actions, grant_multi_agent, revoke_multi_agent)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('userprofile')

    @admin.display(boolean=True, description='多 Agent 对话')
    def multi_agent_access(self, obj):
        if obj.is_staff or obj.is_superuser:
            return obj.is_active
        try:
            return obj.is_active and obj.userprofile.can_configure_multi_agent
        except UserProfile.DoesNotExist:
            return False

    def has_multi_agent_grant_permission(self, request):
        return request.user.has_perm('auth.change_user') and request.user.has_perm('web.change_userprofile')


admin.site.unregister(User)
admin.site.register(User, CommunityUserAdmin)


@admin.register(ListeningRoom)
class ListeningRoomAdmin(UpdatedContentAdmin):
    list_display = ('name', 'owner', 'mode', 'is_playing', 'updated_at')
    search_fields = ('name', 'owner__user__username')
    list_filter = ('mode', 'is_playing')
    readonly_fields = ('revision', 'position', 'position_updated_at', 'current_entry', 'is_playing')
    raw_id_fields = ('owner',)
    inlines = (ListeningEntryInline,)
    exclude = ('shuffle_pool', 'playback_history', 'history_index')
    list_select_related = ('owner__user',)

    def save_formset(self, request, form, formset, change):
        super().save_formset(request, form, formset, change)
        _touch_listening_rooms([form.instance.pk])


@admin.register(ListeningEntry)
class ListeningEntryAdmin(ContentAdmin):
    list_display = ('room', 'song', 'requested_by', 'position')
    raw_id_fields = ('room', 'song', 'requested_by')
    search_fields = ('room__name', 'song__title', 'song__artist', 'requested_by__user__username')
    list_select_related = ('room', 'song', 'requested_by__user')
    readonly_fields = ('request_id', 'created_at')

    def save_model(self, request, obj, form, change):
        previous = ListeningEntry.objects.filter(pk=obj.pk).values_list('room_id', flat=True).first() if change else None
        super().save_model(request, obj, form, change)
        _touch_listening_rooms([previous, obj.room_id])

    def delete_model(self, request, obj):
        room_id = obj.room_id
        super().delete_model(request, obj)
        _touch_listening_rooms([room_id])

    def delete_queryset(self, request, queryset):
        rooms = list(queryset.values_list('room_id', flat=True))
        super().delete_queryset(request, queryset)
        _touch_listening_rooms(rooms)


@admin.register(ListeningMember)
class ListeningMemberAdmin(ContentAdmin):
    list_display = ('room', 'user', 'last_seen_at')
    raw_id_fields = ('room', 'user')
    search_fields = ('room__name', 'user__user__username')
    list_select_related = ('room', 'user__user')

# Register your models here.
# 4. 用装饰器方式注册UserProfile模型
@admin.register(UserProfile)
class UserProfileAdmin(UpdatedContentAdmin):
    # 5. 设置user字段为   raw_id_fields--(输入框搜索)
    raw_id_fields = ('user',)    # 逗号不能删 - 因为要创建元组(tuple)
    list_display = ('user', 'can_configure_multi_agent', 'theme_style', 'font_family')
    list_filter = ('can_configure_multi_agent', 'theme_style')
    form = ProfileAdminForm
    search_fields = ('user__username', 'user__email', 'user__first_name', 'user__last_name')
    list_editable = ('can_configure_multi_agent',)
    actions = (grant_multi_agent, revoke_multi_agent)
    list_select_related = ('user',)
    readonly_fields = ('create_time', 'update_time')
    fieldsets = (
        ('账号与资料', {'fields': ('user', 'photo', 'profile')}),
        ('外观与背景', {'fields': ('theme_style', 'font_family', 'background_image', 'background_opacity')}),
        ('功能授权', {'fields': ('can_configure_multi_agent',)}),
        ('时间记录', {'classes': ('collapse',), 'fields': ('create_time', 'update_time')}),
    )

    def has_multi_agent_grant_permission(self, request):
        return self.has_change_permission(request)

@admin.register(Character)      #把Character模型注册到Django后台
class CharacterAdmin(UpdatedContentAdmin):
    raw_id_fields = ('author','voice')     # raw_id_fields让author字段用输入框而不是下拉框显示
    list_display = ('name', 'author', 'voice', 'update_time')
    search_fields = ('name', 'profile', 'author__user__username')
    list_filter = ('voice', 'create_time')
    list_select_related = ('author__user', 'voice')
    readonly_fields = ('create_time', 'update_time')

#Voice中没有外键，直接添加
@admin.register(Voice)
class VoiceAdmin(ContentAdmin):
    list_display = ('name', 'voice_id', 'realtime_voice_id', 'realtime_voice_model', 'create_time')
    search_fields = ('name', 'voice_id', 'realtime_voice_id')
    date_hierarchy = 'create_time'
    readonly_fields = ('create_time',)

@admin.register(Friend)
class FriendAdmin(UpdatedContentAdmin):
    raw_id_fields = ('me','character',)
    list_display = ('me', 'character', 'update_time')
    search_fields = ('me__user__username', 'character__name', 'memory')
    list_select_related = ('me__user', 'character__author__user')
    readonly_fields = ('create_time', 'update_time')
@admin.register(Tag)
class TagAdmin(ContentAdmin):
    list_display = ('name',)
    search_fields = ('name',)
@admin.register(Blog)
class BlogAdmin(UpdatedContentAdmin):
    raw_id_fields = ('author',)
    autocomplete_fields = ('tags',)
    list_display = ('title', 'author', 'is_public', 'update_time', 'create_time')
    search_fields = ('title', 'content', 'tags__name', 'author__user__username')
    list_filter = ('is_public', 'tags', 'create_time')
    list_select_related = ('author__user',)
    readonly_fields = ('create_time', 'update_time')
    date_hierarchy = 'create_time'

@admin.register(Message)
class MessageAdmin(ContentAdmin):
    raw_id_fields = ('friend',)
    list_display = ('id', 'friend', 'source', 'message_preview', 'total_tokens', 'create_time')
    search_fields = ('user_message', 'output', 'friend__me__user__username', 'friend__character__name')
    list_filter = ('source', 'create_time')
    list_select_related = ('friend__me__user', 'friend__character')
    readonly_fields = ('create_time',)
    date_hierarchy = 'create_time'

    @admin.display(description='用户消息')
    def message_preview(self, obj):
        return obj.user_message[:80]

@admin.register(VoiceCall)
class VoiceCallAdmin(ContentAdmin):
    raw_id_fields = ('friend',)
    list_display = ('id', 'friend', 'status', 'voice_name', 'duration_seconds', 'started_at', 'ended_at')
    list_filter = ('status', 'started_at')
    search_fields = ('friend__me__user__username', 'friend__character__name', 'transcript_summary')
    list_select_related = ('friend__me__user', 'friend__character')
    readonly_fields = ('started_at', 'connected_at', 'ended_at', 'duration_seconds', 'performance', 'consent_at')

# 简单注册 - 使用默认的展示方式
@admin.register(SystemPrompt)
class SystemPromptAdmin(UpdatedContentAdmin):
    list_display = ('title', 'order_number', 'update_time')
    list_editable = ('order_number',)
    search_fields = ('title', 'prompt')
    ordering = ('order_number', 'id')
    readonly_fields = ('create_time', 'update_time')
@admin.register(MultiAgentRoom)
class MultiAgentRoomAdmin(UpdatedContentAdmin):
    list_display = ('name', 'owner', 'model_name', 'agent_count', 'flow_mode', 'turn_order', 'updated_at')
    search_fields = ('name', 'topic', 'owner__user__username')
    list_filter = ('model_name', 'flow_mode', 'turn_order', 'is_active')
    raw_id_fields = ('owner',)
    inlines = (MultiAgentParticipantInline,)
    list_select_related = ('owner__user',)
    readonly_fields = ('created_at', 'updated_at')

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.runs.filter(status__in=('running', 'paused'), lease_expires_at__gt=now()).exists():
            return tuple(field.name for field in obj._meta.fields)
        return super().get_readonly_fields(request, obj)


@admin.register(MultiAgentParticipant)
class MultiAgentParticipantAdmin(ContentAdmin):
    list_display = ('display_name', 'room', 'model_name', 'order_number', 'enabled')
    search_fields = ('display_name', 'room__name')
    list_filter = ('enabled',)
    raw_id_fields = ('room', 'character')
    form = MultiAgentParticipantForm
    list_select_related = ('room',)

    def has_delete_permission(self, request, obj=None):
        if obj and obj.room.runs.filter(status__in=('running', 'paused'), lease_expires_at__gt=now()).exists():
            return False
        return super().has_delete_permission(request, obj)


@admin.register(MultiAgentMessage)
class MultiAgentMessageAdmin(ContentAdmin):
    list_display = ('room', 'speaker_name', 'speaker_type', 'status', 'turn_number', 'created_at')
    search_fields = ('room__name', 'speaker_name', 'content')
    list_filter = ('speaker_type', 'status', 'created_at')
    raw_id_fields = ('room', 'participant', 'run')
    list_select_related = ('room',)
    readonly_fields = ('created_at',)


@admin.register(MultiAgentRun)
class MultiAgentRunAdmin(ContentAdmin):
    list_display = ('room', 'initiator', 'status', 'current_speaker', 'created_at', 'finished_at')
    list_filter = ('status', 'created_at')
    search_fields = ('room__name', 'initiator__user__username')
    raw_id_fields = ('room', 'initiator')
    readonly_fields = ('id', 'room', 'initiator', 'status', 'current_speaker', 'created_at', 'updated_at', 'lease_expires_at', 'finished_at')
    list_select_related = ('room', 'initiator__user')
    actions = ('pause_discussions', 'resume_discussions', 'stop_discussions')

    def change_discussions(self, request, queryset, source, target):
        selection = queryset.filter(status__in=source)
        with transaction.atomic():
            ids = list(selection.values_list('pk', flat=True))
            values = {'status': target, 'updated_at': now()}
            if target == 'stopped':
                values['finished_at'] = now()
            count = selection.update(**values)
            if target == 'stopped':
                MultiAgentMessage.objects.filter(run_id__in=ids, status='streaming').update(status='interrupted')
            for obj in queryset.filter(pk__in=ids):
                self.log_change(request, obj, f'讨论状态：{target}')
        self.message_user(request, f'已更新 {count} 轮讨论')

    @admin.action(description='暂停所选讨论', permissions=['change'])
    def pause_discussions(self, request, queryset):
        self.change_discussions(request, queryset, ('running',), 'paused')

    @admin.action(description='继续所选讨论', permissions=['change'])
    def resume_discussions(self, request, queryset):
        self.change_discussions(request, queryset, ('paused',), 'running')

    @admin.action(description='打断所选讨论并保留已生成内容', permissions=['change'])
    def stop_discussions(self, request, queryset):
        self.change_discussions(request, queryset, ('running', 'paused'), 'stopped')

    def has_add_permission(self, request):
        return False


@admin.register(ChatRoom)
class ChatRoomAdmin(ContentAdmin):
    list_display = ('name', 'owner', 'is_public', 'member_count', 'last_message_at')
    search_fields = ('name', 'description', 'owner__user__username')
    list_filter = ('is_public',)
    raw_id_fields = ('owner',)
    list_select_related = ('owner__user',)
    inlines = (ChatRoomMemberInline,)
    readonly_fields = ('created_at', 'last_message_at')

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_member_count=Count('members', distinct=True))

    @admin.display(description='成员数')
    def member_count(self, obj):
        return obj._member_count


@admin.register(ChatRoomMember)
class ChatRoomMemberAdmin(ContentAdmin):
    list_display = ('room', 'user', 'nickname', 'joined_at', 'last_read_at')
    search_fields = ('room__name', 'user__user__username', 'nickname')
    raw_id_fields = ('room', 'user')
    list_select_related = ('room', 'user__user')
    readonly_fields = ('joined_at', 'last_seen_at')


@admin.register(ChatRoomMessage)
class ChatRoomMessageAdmin(ContentAdmin):
    list_display = ('room', 'sender', 'message_type', 'created_at')
    search_fields = ('room__name', 'sender__user__username', 'content')
    list_filter = ('message_type', 'created_at')
    raw_id_fields = ('room', 'sender')
    list_select_related = ('room', 'sender__user')
    readonly_fields = ('created_at',)

@admin.register(Song)
class SongAdmin(UpdatedContentAdmin):
    list_display = ('title', 'artist', 'uploader', 'genre', 'play_count', 'created_at')
    search_fields = ('title', 'artist', 'album', 'lyrics', 'uploader__user__username')
    list_filter = ('genre', 'created_at')
    raw_id_fields = ('uploader',)
    list_select_related = ('uploader__user',)
    readonly_fields = ('created_at', 'updated_at', 'play_count')

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        _touch_listening_rooms(ListeningEntry.objects.filter(song=obj).values_list('room_id', flat=True))

    def delete_model(self, request, obj):
        rooms = list(ListeningEntry.objects.filter(song=obj).values_list('room_id', flat=True))
        super().delete_model(request, obj)
        _touch_listening_rooms(rooms)

    def delete_queryset(self, request, queryset):
        rooms = list(ListeningEntry.objects.filter(song__in=queryset).values_list('room_id', flat=True))
        super().delete_queryset(request, queryset)
        _touch_listening_rooms(rooms)


@admin.register(Playlist)
class PlaylistAdmin(UpdatedContentAdmin):
    list_display = ('name', 'owner', 'is_public', 'updated_at')
    search_fields = ('name', 'description', 'owner__user__username')
    raw_id_fields = ('owner',)
    list_filter = ('is_public',)
    list_select_related = ('owner__user',)
    inlines = (PlaylistSongInline,)
    readonly_fields = ('created_at', 'updated_at')


@admin.register(PlaylistSong)
class PlaylistSongAdmin(ContentAdmin):
    list_display = ('playlist', 'song', 'position', 'added_at')
    raw_id_fields = ('playlist', 'song')
    search_fields = ('playlist__name', 'song__title', 'song__artist')
    list_select_related = ('playlist', 'song')
    readonly_fields = ('added_at',)


from web.models.cinema import Movie, MoviePreference, CinemaRoom, CinemaMember, CinemaMessage
from web.models.blog_image import BlogImage

@admin.register(Movie)
class MovieAdmin(ContentAdmin):
    list_display = ('title','owner','category','is_public','duration','play_count')
    list_filter = ('is_public','category')
    search_fields = ('title','description','owner__user__username')
    raw_id_fields = ('owner',)

@admin.register(CinemaRoom)
class CinemaRoomAdmin(ContentAdmin):
    list_display = ('name','owner','movie','is_playing','revision')
    raw_id_fields = ('owner','movie')

@admin.register(BlogImage)
class BlogImageAdmin(ContentAdmin):
    list_display = ('id','owner','blog','created_at')
    raw_id_fields = ('owner','blog')
    readonly_fields = ('file','draft_id','created_at')

admin.site.register([MoviePreference,CinemaMember,CinemaMessage], ContentAdmin)

from web.models.vocabulary import VocabularyWord, VocabularyProgress, VocabularyRoom, VocabularyMember, VocabularyAnswer

@admin.register(VocabularyWord)
class VocabularyWordAdmin(ContentAdmin):
    list_display = ('term', 'translation', 'category', 'part_of_speech', 'active')
    list_filter = ('category', 'active')
    search_fields = ('term', 'translation', 'hint')
    list_editable = ('active',)

    def has_delete_permission(self, request, obj=None):
        # Disable entries instead; games retain snapshots and progress references.
        return False

@admin.register(VocabularyProgress)
class VocabularyProgressAdmin(ContentAdmin):
    list_display = ('user', 'word', 'attempts', 'correct', 'mistakes', 'box', 'favorite', 'due_at')
    raw_id_fields = ('user', 'word')
    list_filter = ('box', 'favorite')
    search_fields = ('user__username', 'word__term')
    readonly_fields = ('attempts', 'correct', 'mistakes', 'box', 'updated_at')

@admin.register(VocabularyRoom)
class VocabularyRoomAdmin(ContentAdmin):
    list_display = ('name', 'code', 'owner', 'mode', 'state', 'updated_at')
    list_filter = ('mode', 'state', 'is_public')
    search_fields = ('name', 'code', 'owner__username')
    raw_id_fields = ('owner',)
    readonly_fields = ('code', 'state', 'deck', 'game_id', 'round_index', 'round_started_at', 'reveal_at', 'revision', 'player_count', 'created_at', 'updated_at')

    def has_add_permission(self, request):
        return False

    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in self.model._meta.fields if field.name not in ('name', 'is_public'))

@admin.register(VocabularyMember, VocabularyAnswer)
class VocabularyGameRecordAdmin(ContentAdmin):
    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in self.model._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
