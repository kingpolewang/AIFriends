#创建blog post
from django.db import transaction
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.blog import Blog, Tag
from web.models.user import UserProfile


class CreateBlogView(APIView):
    permission_classes = [IsAuthenticated]
    def post(self, request):
        try:
            user = request.user
            author = UserProfile.objects.get(user=user)
            title = str(request.data.get('title') or '').strip()
            content = str(request.data.get('content') or '').strip()
            cover_photo = request.FILES.get('cover_photo', None)
            tags_name = request.data.getlist('tags')
            if not title:
                return Response({
                    'result': '标题不能为空',
                })
            if not content:
                return Response({
                    'result': '内容不能为空'
                })
            if cover_photo and (not (cover_photo.content_type or '').startswith('image/') or cover_photo.size > 10 * 1024 * 1024):
                return Response({'result': '封面必须是图片且不能超过10MB'}, status=400)
            clean_tags = list(dict.fromkeys(str(name).strip().lower()[:10] for name in tags_name if str(name).strip()))[:8]
            with transaction.atomic():
                blog = Blog.objects.create(author=author, title=title[:100], content=content, cover_photo=cover_photo, create_time=timezone.now(), update_time=timezone.now())
                blog.tags.set([Tag.objects.get_or_create(name=name)[0] for name in clean_tags])
            return Response({
                'result': 'success',
            })
        except Exception:
            return Response({'result':'系统异常，请稍后重试'}, status=500)

