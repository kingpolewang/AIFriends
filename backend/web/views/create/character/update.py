from web.services.image_inputs import image_input
from rest_framework.exceptions import ValidationError
#更新角色
from django.utils.timezone import now

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.character import Character, Voice
from web.views.utils.photo import delete_stored_file, file_snapshot


class UpdateCharacterView(APIView):
    permission_classes = [IsAuthenticated]
    def post(self, request):
        try:
            character_id = request.data['character_id']
            character = Character.objects.get(id=character_id,author__user=request.user)
            name = request.data['name'].strip()
            profile = request.data['profile'].strip()[:100000]
            # request.FILES 是Django处理文件上传的核心组件，用于接收客户端上传的文件数据
            #是一个类似字典的对象，包含所有上传的文件
            # 只有在POST请求且包含 enctype="multipart/form-data" 时才有数据
            #每个文件都是一个 UploadedFile 对象
            photo = image_input(request, 'photo')
            background_image = image_input(request, 'background_image')
            voice_id = request.data['voice_id']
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

            voice=Voice.objects.get(id=voice_id)

            character.voice = voice
            character.name = name
            character.profile = profile
            character.update_time = now()
            character.save()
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
