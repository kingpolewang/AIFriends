"""Helpers for replacing and removing uploaded files safely."""

from django.core.files.storage import default_storage


PROTECTED_FILE_NAMES = {
    'user/photos/default.png',
}


def file_snapshot(field_file):
    """Return a stable ``(name, storage)`` snapshot before replacing a file."""

    if not field_file:
        return None, default_storage
    return getattr(field_file, 'name', None), getattr(field_file, 'storage', default_storage)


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

    The current row can be excluded with ``instance`` after an update.  Django's
    storage API is used instead of constructing a local filesystem path so this
    also works with remote storage backends.
    """

    if not name:
        return False

    protected = PROTECTED_FILE_NAMES | set(protected_names or ())
    if name in protected:
        return False

    if model is not None and field_name:
        references = model.objects.filter(**{field_name: name})
        if instance is not None and getattr(instance, 'pk', None):
            references = references.exclude(pk=instance.pk)
        if references.exists():
            return False

    try:
        (storage or default_storage).delete(name)
    except Exception:
        # A storage outage must not turn a successful database update into a
        # failed request.  The orphan can be found by a later cleanup job.
        return False
    return True


def remove_old_photo(photo, **kwargs):
    """Backward-compatible wrapper used by older views."""

    name, storage = file_snapshot(photo)
    return delete_stored_file(name, storage=storage, **kwargs)
