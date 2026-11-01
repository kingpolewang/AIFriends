from django.http import HttpResponse
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from web.services.remote_media import RemoteMediaError, image_from_url


class ImageImportThrottle(UserRateThrottle):
    rate = '15/min'


class ImageFromURLView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ImageImportThrottle]

    def post(self, request):
        try:
            image = image_from_url(request.data.get('url'))
        except (RemoteMediaError, OSError, ValueError) as error:
            # Validation messages never include cookies, query strings or internal addresses.
            return Response({'result': str(error) if isinstance(error, RemoteMediaError) else '图片导入失败，请检查链接或稍后重试'}, status=400)
        response = HttpResponse(image.read(), content_type=image.content_type)
        response['Content-Disposition'] = f'attachment; filename="{image.name}"'
        response['Cache-Control'] = 'private, no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        return response
