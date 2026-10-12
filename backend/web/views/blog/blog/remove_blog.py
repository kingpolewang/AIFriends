#删除博客
# /api/blog/remove/
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.blog import Blog, Tag
from web.views.utils.photo import delete_stored_file, file_snapshot


class RemoveBlogView(APIView):
    permission_classes = (IsAuthenticated,)
    def post(self,request):
        try:
            blog_id = request.data.get('blog_id')
            blog = Blog.objects.get(id=blog_id,author__user=request.user)
            cover_name, cover_storage = file_snapshot(blog.cover_photo)
            blog.delete()
            delete_stored_file(cover_name, storage=cover_storage, model=Blog, field_name='cover_photo')
            Tag.objects.filter(blog__isnull=True).delete()
            return Response({
                'result': 'success',
            })
        except Blog.DoesNotExist:
            return Response({'result': '博客不存在或无权删除'}, status=404)
        except Exception:
            return Response({'result': '系统异常，请稍后重试'}, status=500)
