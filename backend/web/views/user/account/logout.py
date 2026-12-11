from django.conf import settings
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]      #强制登录才能访问
    def post(self, request):
        response = Response({
            'result':'success'
        })
        response.delete_cookie('refresh_token', domain=settings.AUTH_COOKIE_DOMAIN, samesite='Lax')
        return response
