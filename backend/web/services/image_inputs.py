from rest_framework.exceptions import ValidationError
from web.services.remote_media import public_target, RemoteMediaError, image_from_bytes


def image_input(request, name, *, limit=10 * 1024 * 1024):
    upload = request.FILES.get(name)
    if upload:
        if not (upload.content_type or '').startswith('image/') or upload.size > limit:
            raise ValidationError({'result': '请选择有效图片，且不要超过允许的上传大小'})
        try:
            return image_from_bytes(upload.read(limit + 1), max_bytes=limit)
        except RemoteMediaError as error:
            raise ValidationError({'result': str(error)}) from None
    value = request.data.get(name)
    if isinstance(value, str) and value.strip():
        try:
            return public_target(value, resolve=False)[0]
        except RemoteMediaError:
            raise ValidationError({'result': '图片链接必须是有效的公网 HTTP/HTTPS 地址'}) from None
    return None
