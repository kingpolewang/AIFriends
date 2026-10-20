import logging

from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.blog import Blog
from web.services.blog_visibility import visible_blogs


logger = logging.getLogger(__name__)

# api/blog/detail/<int:blog_id>/
class GetBlogDetailView(APIView):
    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response['Cache-Control'] = 'private, no-store'
        return response

    def get(self, request,blog_id):
        try:
            blog = visible_blogs(request.user).select_related('author__user').prefetch_related('tags').get(id=blog_id)
            author = blog.author
            return Response({
                'result': 'success',
                'blog':{
                    'id':blog.id,
                    'title':blog.title,
                    'content': blog.content,
                    'is_public': blog.is_public,
                    'create_time': blog.create_time.isoformat(),
                    'update_time': blog.update_time.isoformat(),
                    'cover_photo': blog.cover_photo.url if getattr(blog.cover_photo, 'name', None) else None,
                    'tags':[tag.name for tag in blog.tags.all()],
                    'author':{
                        'user_id':author.user_id,
                        'username': author.user.username,
                        'photo': author.photo.url if getattr(author.photo, 'name', None) else None,
                    }
                }
            })
        except Blog.DoesNotExist:
            return Response({'result':'博客不存在'},status=404)
        except Exception:
            logger.exception('博客详情接口异常')
            return Response({'result':'系统异常'},status=500)
