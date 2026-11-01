#获取所有博客
import logging

from django.db.models import Q
from django.db.models.functions import Substr
from web.services.search import pagination, search_query, search_rows
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.blog import Blog


logger = logging.getLogger(__name__)

#api/blog/list/?items_count=0
class GetAllBlogsView(APIView):
    def get(self, request):
        try:
            items_count, page_size = pagination(request.query_params, default=6, maximum=12)
            query = search_query(request.query_params.get('q'))
            blogs_query = search_rows(Blog.objects.filter(is_public=True), query,
                {'title': 30, 'content': 1, 'author__user__username': 4}, primary='title',
                extra=lambda term: Q(pk__in=Blog.tags.through.objects.filter(tag__name__icontains=term).values('blog_id')))
            order = ['-search_rank', '-create_time', '-id'] if query else ['-create_time', '-id']
            blogs_raw = list(blogs_query.select_related('author__user').prefetch_related('tags')
                .annotate(search_excerpt=Substr('content', 1, 180)).defer('content')
                .order_by(*order)[items_count:items_count+page_size+1])
            has_more = len(blogs_raw) > page_size
            blogs = []
            for blog in blogs_raw[:page_size]:
                author = blog.author
                blogs.append({
                    'id': blog.id,
                    'title': blog.title,
                    'excerpt': blog.search_excerpt,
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
                'has_more': has_more,
                'query': query,
            })
        except (TypeError, ValueError) as error:
            return Response({'result': str(error)}, status=400)
        except Exception:
            logger.exception('博客列表接口异常')
            return Response({'result': '系统异常，请稍后重试'}, status=500)
