import logging

from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from web.models.user import UserProfile


logger = logging.getLogger(__name__)


class RegisterView(APIView):
    def post(self, request):
        try:
            username = str(request.data.get('username') or '').strip()
            password = str(request.data.get('password') or '').strip()
            if not username or not password:
                return Response({
                    'result':'用户名或密码不能为空'
                })
            if User.objects.filter(username=username).exists():
                return Response({
                    'result':'用户名已存在'
                })
            # 资料写入失败时同时回滚账号，避免留下无法正常登录的半成品账号。
            with transaction.atomic():
                user = User.objects.create_user(username=username, password=password)
                user_profile = UserProfile.objects.create(user=user)

            refresh = RefreshToken.for_user(user)  # 生成jwt
            response = Response({
                'result': 'success',
                'access': str(refresh.access_token),
                'user_id': user.id,
                'username': user.username,
                'photo': user_profile.photo.url if getattr(user_profile.photo, 'name', None) else None,
                'profile': user_profile.profile,
                'theme_style': user_profile.theme_style,
                'font_family': user_profile.font_family,
                'background_opacity': user_profile.background_opacity,
                'background_image': user_profile.background_image.url if user_profile.background_image else None,
            })
            response.set_cookie(
                key='refresh_token',
                value=str(refresh),
                httponly=True,
                samesite='Lax',
                secure=True,
                domain=settings.AUTH_COOKIE_DOMAIN,
                max_age=86400 * 7,
            )
            return response
        except Exception:
            logger.exception('用户注册接口异常')
            return Response({
                'result':'系统异常，请稍后重试'
            })
