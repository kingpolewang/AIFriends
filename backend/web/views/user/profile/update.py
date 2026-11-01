from web.services.image_inputs import image_input
from rest_framework.exceptions import ValidationError
from django.contrib.auth.models import User
from django.db import transaction
from django.utils.timezone import now
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from web.models.user import UserProfile
from web.views.utils.photo import delete_stored_file, file_snapshot

# 新界面展示的 8 个 Google Fonts 中文字体。旧值继续保留，防止历史资料无法再次保存。
ALLOWED_FONTS = {
    'Noto Sans SC', 'Noto Serif SC', 'LXGW WenKai', 'ZCOOL XiaoWei', 'ZCOOL KuaiLe',
    'Ma Shan Zheng', 'Long Cang', 'Liu Jian Mao Cao',
    # 历史值兼容列表，读取后会在前端映射到新的 Google Fonts family。
    '思源黑体', 'HarmonyOS Sans SC', '微软雅黑', '宋体', '黑体', '楷体', '仿宋', '等线',
    '阿里巴巴普惠体', '霞鹜文楷', '站酷快乐体', '优设标题黑', '庞门正道标题体',
    'Inter', 'Roboto', 'Open Sans', 'Noto Sans',
}


class UpdateProfileView(APIView):
    permission_classes = [IsAuthenticated]
    def post(self, request):
        try:
            user = request.user
            user_profile = UserProfile.objects.get(user=user)
            username = str(request.data.get('username') or '').strip()
            profile = str(request.data.get('profile') or '').strip()[:500]
            photo = image_input(request, 'photo')
            background_image = image_input(request, 'background_image')
            try:
                theme_style = int(request.data.get('theme_style', user_profile.theme_style))
            except (TypeError, ValueError):
                theme_style = user_profile.theme_style
            font_family = str(request.data.get('font_family') or user_profile.font_family).strip()
            try:
                background_opacity = int(request.data.get('background_opacity', user_profile.background_opacity))
            except (TypeError, ValueError):
                background_opacity = user_profile.background_opacity

            if not username:
                return Response({
                    'result': '用户名不能为空'
                })
            if not profile:
                return Response({
                    'result': '简介不能为空'
                })
            if theme_style not in range(1, 7):
                return Response({'result': '主题风格无效'})
            if font_family not in ALLOWED_FONTS:
                return Response({'result': '字体选项无效'}, status=400)
            if not 10 <= background_opacity <= 90:
                return Response({'result': '背景透明度必须在10到90之间'}, status=400)
            if background_image and not isinstance(background_image, str) and not (background_image.content_type or '').startswith('image/'):
                return Response({'result': '网站背景必须是图片文件'})
            if background_image and not isinstance(background_image, str) and background_image.size > 10 * 1024 * 1024:
                return Response({'result': '网站背景图片不能超过10MB'})
            if username != user.username and User.objects.filter(username=username).exists():
                return Response({
                    'result': '用户名已存在'
                })

            old_photo_name, old_photo_storage = file_snapshot(user_profile.photo) if photo else (None, None)
            old_background_name, old_background_storage = file_snapshot(user_profile.background_image) if background_image else (None, None)
            if photo:
                user_profile.photo = photo
            user_profile.profile = profile
            user_profile.theme_style = theme_style
            user_profile.font_family = font_family
            user_profile.background_opacity = background_opacity
            if background_image:
                user_profile.background_image = background_image
            user_profile.update_time = now()
            with transaction.atomic():
                user_profile.save()
                user.username = username
                user.save()
            if photo:
                delete_stored_file(
                    old_photo_name,
                    storage=old_photo_storage,
                    model=UserProfile,
                    field_name='photo',
                    instance=user_profile,
                )
            if background_image:
                delete_stored_file(
                    old_background_name,
                    storage=old_background_storage,
                    model=UserProfile,
                    field_name='background_image',
                    instance=user_profile,
                )
            return Response({
                'result': 'success',
                'user_id': user.id,
                'username': user.username,
                'profile': user_profile.profile,
                'photo': user_profile.photo.url,
                'theme_style': user_profile.theme_style,
                'font_family': user_profile.font_family,
                'background_opacity': user_profile.background_opacity,
                'background_image': user_profile.background_image.url if user_profile.background_image else None,
            })
        except ValidationError as error:
            return Response(error.detail, status=400)
        except Exception as e:
            return Response({
                'result': '系统异常，请稍后重试'
            })
