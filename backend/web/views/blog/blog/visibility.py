from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from web.models.blog import Blog
from web.services.blog_visibility import parse_is_public


class BlogVisibilityView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        try:
            blog_id = int(request.data.get('blog_id'))
            if 'is_public' not in request.data:
                raise ValueError('请选择文章可见范围')
            is_public = parse_is_public(request.data['is_public'])
        except (TypeError, ValueError):
            return Response({'result': '文章或可见范围参数无效'}, status=400)
        changed = Blog.objects.filter(id=blog_id, author__user=request.user).update(is_public=is_public, update_time=timezone.now())
        if not changed:
            return Response({'result': '博客不存在或无权修改'}, status=404)
        return Response({'result': 'success', 'is_public': is_public})
