import logging
from rest_framework.exceptions import ValidationError
from web.services.image_inputs import image_input
from web.services.blog_images import reconcile_images, request_tags
#创建blog post
from django.db import transaction
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.blog import Blog, Tag
from web.models.user import UserProfile
from web.services.blog_visibility import parse_is_public


class CreateBlogView(APIView):
    permission_classes = [IsAuthenticated]
    def post(self, request):
        try:
            user = request.user
            author = UserProfile.objects.get_or_create(user=user)[0]
            title = str(request.data.get('title') or '').strip()
            content = str(request.data.get('content') or '').strip()
            cover_photo = image_input(request, 'cover_photo')
            tags_name = request_tags(request.data)
            is_public = parse_is_public(request.data.get('is_public', True))
            if not title:
                return Response({
                    'result': '标题不能为空',
                })
            if not content:
                return Response({
                    'result': '内容不能为空'
                })
            if cover_photo and not isinstance(cover_photo, str) and (not (cover_photo.content_type or '').startswith('image/') or cover_photo.size > 10 * 1024 * 1024):
                return Response({'result': '封面必须是图片且不能超过10MB'}, status=400)
            clean_tags = list(dict.fromkeys(str(name).strip().lower()[:10] for name in tags_name if str(name).strip()))[:8]
            with transaction.atomic():
                blog = Blog.objects.create(author=author, title=title[:100], content=content, is_public=is_public, cover_photo=cover_photo, create_time=timezone.now(), update_time=timezone.now())
                blog.tags.set([Tag.objects.get_or_create(name=name)[0] for name in clean_tags])
                reconcile_images(blog, request.data.get('draft_id'))
            return Response({
                'result': 'success', 'blog_id': blog.id,
            })
        except ValidationError as error:
            return Response(error.detail, status=400)
        except ValueError as error:
            return Response({'result': str(error)}, status=400)
        except Exception:
            logging.getLogger(__name__).exception('博客发布失败')
            return Response({'result':'系统异常，请稍后重试'}, status=500)

