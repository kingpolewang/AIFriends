"""Helpers for replacing and removing uploaded files safely."""

from django.core.files.storage import default_storage
from django.apps import apps
from django.db import models, transaction


PROTECTED_FILE_NAMES = {
    'user/photos/default.png',
}


def safe_file_url(field_file, default=''):
    """Return a stored or remote file URL without failing on empty file fields."""
    if not getattr(field_file, 'name', None):
        return default
    try:
        return field_file.url
    except (AttributeError, OSError, ValueError):
        return default


def file_snapshot(field_file):
    """Return a stable ``(name, storage)`` snapshot before replacing a file."""

    if not field_file:
        return None, default_storage
    return getattr(field_file, 'name', None), getattr(field_file, 'storage', default_storage)


def file_is_referenced(name):
    """Check consumers across models, including Markdown image references."""
    for model in apps.get_app_config('web').get_models():
        if model._meta.model_name == 'blogimage':
            continue  # Ownership tracking is not an actual image reference.
        fields = [field for field in model._meta.fields if isinstance(field, models.FileField)]
        query = models.Q()
        for field in fields:
            query |= models.Q(**{field.name: name})
        if fields and model._default_manager.filter(query).exists():
            return True
    return apps.get_model('web', 'Blog').objects.filter(content__contains=name).exists()


def delete_stored_file(
    name,
    *,
    storage=None,
    model=None,
    field_name=None,
    instance=None,
    protected_names=None,
):
    """Delete a stored file when no model row still references it.

    All file fields and blog bodies are checked again after the transaction
    commits. ``model``, ``field_name`` and ``instance`` remain accepted for older
    callers; an active reference is never excluded from the safety check.
    """

    if not name or str(name).startswith(('http://', 'https://')):
        return False

    protected = PROTECTED_FILE_NAMES | set(protected_names or ())
    if name in protected:
        return False

    def cleanup():
        if file_is_referenced(name):
            return False
        try:
            (storage or default_storage).delete(name)
        except Exception:
            import logging
            logging.getLogger(__name__).warning('旧上传文件清理失败，将保留供稍后检查：%s', name)
            return False
        return True

    if transaction.get_connection().in_atomic_block:
        transaction.on_commit(cleanup)
        return True
    return cleanup()


def remove_old_photo(photo, **kwargs):
    """Backward-compatible wrapper used by older views."""

    name, storage = file_snapshot(photo)
    return delete_stored_file(name, storage=storage, **kwargs)
