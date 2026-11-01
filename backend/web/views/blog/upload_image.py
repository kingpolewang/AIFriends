from web.models.blog_image import BlogImage
from web.models.user import UserProfile
from web.services.remote_media import image_from_bytes, RemoteMediaError
import uuid

from django.core.files.storage import default_storage
from django.utils.encoding import iri_to_uri
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView


class BlogImageUploadView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        image = request.FILES.get('file')
        if not image:
            return Response({'error': '请选择图片'}, status=400)
        if not (image.content_type or '').startswith('image/'):
            return Response({'error': '只支持图片文件'}, status=400)
        if image.size > 8 * 1024 * 1024:
            return Response({'error': '图片不能超过8MB'}, status=400)
        original_name = image.name
        try:
            image = image_from_bytes(image.read())
            draft_id = uuid.UUID(str(request.data.get('draft_id'))) if request.data.get('draft_id') else uuid.uuid4()
        except (ValueError, RemoteMediaError):
            return Response({'error': '图片或草稿编号无效'}, status=400)
        ext = image.name.rsplit('.', 1)[-1]
        name = default_storage.save(f'blog/content/{request.user.id}_{uuid.uuid4().hex}.{ext}', image)
        profile = UserProfile.objects.get_or_create(user=request.user)[0]
        asset = BlogImage.objects.create(owner=profile, file=name, draft_id=draft_id)
        url = iri_to_uri(default_storage.url(name))
        # Vditor 的上传成功响应格式。
        return Response({'code': 0, 'data': {'errFiles': [], 'succMap': {original_name: url}, 'image_id': asset.id, 'draft_id': str(draft_id)}})
