from django.db.models import Q

from web.models.blog import Blog


def parse_is_public(value):
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ('true', '1'):
        return True
    if text in ('false', '0'):
        return False
    raise ValueError('请选择公开展示或仅自己可见')


def visible_blogs(user):
    queryset = Blog.objects.all()
    if user.is_authenticated:
        if user.is_staff:
            return queryset
        return queryset.filter(Q(is_public=True) | Q(author__user=user))
    return queryset.filter(is_public=True)
