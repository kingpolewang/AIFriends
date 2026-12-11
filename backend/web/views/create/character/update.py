from web.services.image_inputs import image_input
from rest_framework.exceptions import ValidationError
#更新角色
from django.utils.timezone import now
from django.shortcuts import get_object_or_404
from django.db import transaction

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import serializers
from rest_framework.views import APIView

from web.models.character import Character, Voice
from web.services.voice_enrollment import realtime_model, voice_catalog_item
from web.views.utils.photo import delete_stored_file, file_snapshot


class CharacterVoiceSelection(serializers.Serializer):
    character_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    voice_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    expected_voice_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1, allow_null=True)


class UpdateCharacterView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request):
        selection = CharacterVoiceSelection(data=request.data)
        if not selection.is_valid():
            return Response({'result': '请选择有效的角色和音色'}, status=400)
        data = selection.validated_data
        roles = Character.objects.filter(author__user=request.user)
        character = get_object_or_404(roles, pk=data['character_id'])
        voice = Voice.objects.filter(pk=data['voice_id']).first()
        if voice is None:
            return Response({'result': '该音色已删除，请刷新音色列表'}, status=404)
        updated = roles.filter(pk=character.pk, voice_id=data['expected_voice_id']).update(voice=voice, update_time=now())
        if not updated:
            return Response({'result': '角色音色已在其他页面修改，请刷新后重试'}, status=409)
        return Response({'result': 'success', 'voice': voice_catalog_item(voice, realtime_model())})

    @transaction.atomic
    def post(self, request):
        try:
            character_id = request.data['character_id']
            character = Character.objects.select_for_update().get(id=character_id, author__user=request.user)
            name = request.data['name'].strip()
            profile = request.data['profile'].strip()[:100000]
            # request.FILES 是Django处理文件上传的核心组件，用于接收客户端上传的文件数据
            #是一个类似字典的对象，包含所有上传的文件
            # 只有在POST请求且包含 enctype="multipart/form-data" 时才有数据
            #每个文件都是一个 UploadedFile 对象
            photo = image_input(request, 'photo')
            background_image = image_input(request, 'background_image')
            voice_id = request.data.get('voice_id')
            if voice_id is not None and 'expected_voice_id' in request.data:
                raw_expected = request.data['expected_voice_id']
                try:
                    expected_voice_id = None if raw_expected in (None, '') else int(raw_expected)
                except (TypeError, ValueError):
                    return Response({'result': '已应用的音色参数无效，请刷新后重试'}, status=400)
                if character.voice_id != expected_voice_id:
                    return Response({'result': '角色音色已在其他页面修改，请刷新后重试'}, status=409)
            if not name:
                return Response({
                    'result':'名字不能为空'
                })
            if not profile:
                return Response({
                    'result':'角色介绍不能为空'
                })
            old_photo_name, old_photo_storage = file_snapshot(character.photo) if photo else (None, None)
            old_background_name, old_background_storage = file_snapshot(character.background_image) if background_image else (None, None)
            if photo:
                character.photo = photo
            if background_image:
                character.background_image = background_image

            update_fields = ['name', 'profile', 'update_time']
            if photo:
                update_fields.append('photo')
            if background_image:
                update_fields.append('background_image')
            if voice_id is not None:
                try:
                    character.voice = Voice.objects.get(pk=voice_id)
                except (Voice.DoesNotExist, ValueError, TypeError, OverflowError):
                    return Response({'result': '该音色已删除或无效，请重新选择'}, status=400)
                update_fields.append('voice')
            character.name = name
            character.profile = profile
            character.update_time = now()
            character.save(update_fields=update_fields)
            if photo:
                delete_stored_file(
                    old_photo_name,
                    storage=old_photo_storage,
                    model=Character,
                    field_name='photo',
                    instance=character,
                )
            if background_image:
                delete_stored_file(
                    old_background_name,
                    storage=old_background_storage,
                    model=Character,
                    field_name='background_image',
                    instance=character,
                )
            return Response({
                'result':'success'
            })
        except ValidationError as error:
            return Response(error.detail, status=400)
        except Exception:
            return Response({
                'result': '系统异常,更新角色失败,请稍后重试'
            })
