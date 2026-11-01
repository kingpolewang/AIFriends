from django.db import models
from django.db.models.fields.files import ImageFieldFile


class URLImageFile(ImageFieldFile):
    @property
    def url(self):
        if str(self.name or '').startswith(('https://', 'http://')):
            return self.name
        return super().url


class URLImageField(models.ImageField):
    """Keep existing uploaded paths, or an explicitly selected external URL."""
    attr_class = URLImageFile

    def __init__(self, *args, **kwargs):
        kwargs.setdefault('max_length', 4096)
        super().__init__(*args, **kwargs)
