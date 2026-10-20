#获取所有博客
import logging

from django.db.models import Q
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.blog import Blog


logger = logging.getLogger(__name__)

#api/blog/list/?items_count=0
class GetAllBlogsView(APIView):
    def get(self, request):
        try:
            items_count = max(0, int(request.GET.get('items_count', 0)))
            page_size = min(12, max(1, int(request.GET.get('page_size', 6))))
            query = request.GET.get('q', '').strip()[:80]
            blogs_query = Blog.objects.filter(is_public=True)
            if query:
                blogs_query = blogs_query.filter(Q(title__icontains=query) | Q(content__icontains=query) | Q(tags__name__icontains=query)).distinct()
            blogs_raw = blogs_query.select_related('author__user')\
                            .prefetch_related('tags').order_by('-create_time')[items_count:items_count+page_size]
            blogs = []
            for blog in blogs_raw:
                author = blog.author
                blogs.append({
                    'id': blog.id,
                    'title': blog.title,
                    'excerpt': blog.content[:180],
                    'cover_photo': blog.cover_photo.url if getattr(blog.cover_photo, 'name', None) else None,
                    'tags': [tag.name for tag in blog.tags.all()],
                    'author': {
                        'user_id': author.user_id,
                        'username': author.user.username,
                        'photo': author.photo.url if getattr(author.photo, 'name', None) else None,
                    },
                })
            return Response({
                'result': 'success',
                'blogs': blogs,
                'has_more': len(blogs) == page_size,
                'query': query,
            })
        except (TypeError, ValueError):
            return Response({'result': '分页参数无效'}, status=400)
        except Exception:
            logger.exception('博客列表接口异常')
            return Response({'result': '系统异常，请稍后重试'}, status=500)
