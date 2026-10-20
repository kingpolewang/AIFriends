from rest_framework.permissions import BasePermission

from web.models.user import UserProfile


def can_use_multi_agent(user):
    """Reuse the stored grant; a permission change takes effect on the next request."""
    return bool(user.is_authenticated and user.is_active and (
        user.is_staff or user.is_superuser or
        UserProfile.objects.filter(user=user, can_configure_multi_agent=True).exists()
    ))


class CanUseMultiAgent(BasePermission):
    message = '多 Agent 对话尚未授权，请联系管理员在用户管理中开启权限'

    def has_permission(self, request, view):
        return can_use_multi_agent(request.user)
