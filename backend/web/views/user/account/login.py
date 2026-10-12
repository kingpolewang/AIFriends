import logging

from django.conf import settings
from django.contrib.auth import authenticate
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from web.models.user import UserProfile


logger = logging.getLogger(__name__)


class LoginView(APIView):
    def post(self, request, *args, **kwargs):
        try:
            username = str(request.data.get('username') or '').strip()
            password = str(request.data.get('password') or '').strip()
            if not username or not password:
                return Response({
                    'result': '用户名和密码不能为空',
                })
            user=authenticate(username=username, password=password)
            if user:        #用户名和密码正确
                # 管理后台创建的账号或历史账号可能尚无资料；仅补齐缺失记录。
                user_profile, _ = UserProfile.objects.get_or_create(user=user)
                refresh = RefreshToken.for_user(user)   #生成jwt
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
                    'can_configure_multi_agent': user_profile.can_configure_multi_agent or user.is_staff,
                })
                response.set_cookie(
                    key='refresh_token',
                    value=str(refresh),
                    httponly=True,
                    samesite='Lax',
                    secure=True,
                    domain=settings.AUTH_COOKIE_DOMAIN,
                    max_age=86400 *7,
                )
                return response
            return Response({
                'result': '用户名或密码错误',
            })
        except Exception:
            logger.exception('用户登录接口异常')
            return Response({
                'result': "系统异常，请稍后重试",
            })
