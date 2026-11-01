import uuid
import re
from urllib.parse import unquote
from django.db import transaction
from django.db.models import Q
from web.models.blog import Blog
from web.models.blog_image import BlogImage
from web.views.utils.photo import delete_stored_file


def legacy_image_names(blog, content):
    names = set(re.findall(r'blog/content/\d+_[a-f0-9]{32}(?:_[A-Za-z0-9]{7})?\.(?:jpg|jpeg|png|webp|gif)', unquote(content or ''), re.I))
    prefix = f'blog/content/{blog.author.user_id}_'
    return {name for name in names if name.startswith(prefix)}


def register_legacy_images(blog, content):
    """Adopt this author's old uploads before an existing body changes."""
    from django.core.files.storage import default_storage
    for name in legacy_image_names(blog, content):
        if not BlogImage.objects.filter(file=name).exists() and default_storage.exists(name):
            BlogImage.objects.create(owner=blog.author, blog=blog, file=name)


def discard_unused_image(key):
    asset = BlogImage.objects.filter(pk=key).first()
    if not asset or Blog.objects.filter(content__contains=asset.file.name).exists():
        return False
    if delete_stored_file(asset.file.name, storage=asset.file.storage):
        asset.delete()
        return True
    return False


def reconcile_images(blog, draft_id=None):
    query = Q(blog=blog)
    if draft_id:
        try:
            query |= Q(draft_id=uuid.UUID(str(draft_id)))
        except (ValueError, TypeError):
            pass
    body = unquote(blog.content)
    for asset in BlogImage.objects.filter(query, owner=blog.author):
        if asset.file.name in body:
            if asset.blog_id != blog.id:
                asset.blog = blog
                asset.save(update_fields=['blog'])
        else:
            key = asset.pk
            transaction.on_commit(lambda key=key: discard_unused_image(key))


def request_tags(data):
    value = data.getlist('tags') if hasattr(data, 'getlist') else data.get('tags', [])
    if isinstance(value, str):
        value = value.replace('，', ',').split(',')
    if not isinstance(value, list):
        raise ValueError('标签须为列表或逗号分隔文本')
    values = list(dict.fromkeys(str(name).strip().lower() for name in value if str(name).strip()))
    if len(values) > 8 or any(len(name) > 10 for name in values):
        raise ValueError('最多八个标签，每个标签最多十个字符')
    return values
