import logging

from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework_simplejwt.tokens import RefreshToken

from web.models.user import UserProfile
from web.services.multi_agent_permissions import can_use_multi_agent


logger = logging.getLogger(__name__)


class GetUserInfoView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request):
        try:
            user = request.user
            user_profile, _ = UserProfile.objects.get_or_create(user=user)
            return Response({
                'result': 'success',
                'user_id': user.id,
                'username': user.username,
                'photo': user_profile.photo.url if getattr(user_profile.photo, 'name', None) else None,
                'profile': user_profile.profile,
                'theme_style': user_profile.theme_style,
                'font_family': user_profile.font_family,
                'background_opacity': user_profile.background_opacity,
                'background_image': user_profile.background_image.url if user_profile.background_image else None,
                'can_configure_multi_agent': can_use_multi_agent(user),
            })
        except Exception:
            logger.exception('获取用户信息接口异常')
            return Response({
                'result': '系统异常，请稍后重试'
            })
