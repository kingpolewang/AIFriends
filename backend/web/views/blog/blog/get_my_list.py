#获取我的博客列表
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.blog import Blog


#GET api/blog/my_list/?items_count=0&user_id=2
class GetMyListView(APIView):
    permission_classes = (IsAuthenticated,)
    def get(self, request):
        try:
            items_count = max(0, int(request.query_params.get('items_count', 0)))
            page_size = min(12, max(1, int(request.query_params.get('page_size', 6))))

            blogs_raw = Blog.objects.filter(
                author__user=request.user
            ).prefetch_related('tags').order_by('-update_time')[items_count:items_count + page_size]

            blogs = []

            for blog in blogs_raw:
                blogs.append({
                    'id': blog.id,
                    'title': blog.title,
                    'is_public': blog.is_public,
                    'excerpt': blog.content[:220],
                    'cover_photo': blog.cover_photo.url if blog.cover_photo else None,
                    'tags': [tag.name for tag in blog.tags.all()],
                    'update_time': blog.update_time.isoformat(),
                })

            return Response({
                'result': 'success',
                'blogs': blogs,
                'has_more': len(blogs) == page_size,
            })
        except (TypeError, ValueError):
            return Response({'result': '分页参数无效'}, status=400)
        except Exception:
            return Response({'result': '系统异常，请稍后重试'}, status=500)
