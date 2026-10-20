from django.db import transaction
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.parsers import MultiPartParser, FormParser

from web.models.blog import Blog, Tag
from web.services.blog_visibility import parse_is_public
from web.views.utils.photo import delete_stored_file, file_snapshot


class UpdateBlogView(APIView):
    permission_classes = (IsAuthenticated,)
    parser_classes = (MultiPartParser, FormParser)

    def post(self, request):
        try:
            blog_id = request.data.get('blog_id')
            title = str(request.data.get('title') or '').strip()
            content = str(request.data.get('content') or '').strip()
            tag_names = request.data.getlist('tags')
            cover_photo = request.FILES.get('cover_photo', None)
            blog = Blog.objects.get(id=blog_id, author__user=request.user)
            is_public = parse_is_public(request.data.get('is_public', blog.is_public))
            if not title:
                return Response({'result': '标题不能为空'})
            if not content:
                return Response({'result': '内容不能为空'})
            if cover_photo and (not (cover_photo.content_type or '').startswith('image/') or cover_photo.size > 10 * 1024 * 1024):
                return Response({'result': '封面必须是图片且不能超过10MB'}, status=400)
            old_cover_name, old_cover_storage = file_snapshot(blog.cover_photo) if cover_photo else (None, None)
            if cover_photo:
                blog.cover_photo = cover_photo
            clean_tags = list(dict.fromkeys(str(name).strip().lower()[:10] for name in tag_names if str(name).strip()))[:8]
            with transaction.atomic():
                blog.title = title[:100]
                blog.content = content
                blog.is_public = is_public
                blog.update_time = timezone.now()
                blog.save()
                blog.tags.set([Tag.objects.get_or_create(name=name)[0] for name in clean_tags])
            if cover_photo:
                delete_stored_file(
                    old_cover_name,
                    storage=old_cover_storage,
                    model=Blog,
                    field_name='cover_photo',
                    instance=blog,
                )
            return Response({
                'result': 'success',
                'cover_photo': blog.cover_photo.url if blog.cover_photo else '',
                'is_public': blog.is_public,
            })


        except Blog.DoesNotExist:
            return Response({'result': '博客不存在或无权修改'}, status=404)
        except (TypeError, ValueError):
            return Response({'result': '博客参数无效'}, status=400)
        except Exception:
            return Response({'result': '系统异常，请稍后重试'}, status=500)
