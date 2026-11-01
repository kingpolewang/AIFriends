"""Clean replaced uploads for every model/API/admin path, after commit."""
from django.db import models, transaction
from django.db.models.signals import pre_save, post_save, pre_delete, post_delete, m2m_changed
from django.dispatch import receiver
from web.models.blog import Blog, Tag
from web.models.cinema import Movie, CinemaRoom, MoviePreference
from web.services.blog_images import discard_unused_image, reconcile_images, register_legacy_images, legacy_image_names
from web.views.utils.photo import delete_stored_file


@receiver(pre_save, dispatch_uid='snapshot-replaced-web-files')
def snapshot_replaced_files(sender, instance, raw=False, update_fields=None, **kwargs):
    if raw or sender._meta.app_label != 'web' or instance._state.adding:
        return
    fields = [field for field in sender._meta.fields if isinstance(field, models.FileField)
              and (update_fields is None or field.name in update_fields)]
    names = [field.name for field in fields]
    if sender is Blog and (update_fields is None or 'content' in update_fields):
        names.append('content')
    if sender is Movie and (update_fields is None or 'source_url' in update_fields):
        names.append('source_url')
    if not names:
        return
    previous = sender._default_manager.filter(pk=instance.pk).values(*names).first()
    if not previous:
        return
    instance._replaced_files = [(previous[field.name], field.storage) for field in fields
                               if previous[field.name] and previous[field.name] != getattr(instance, field.name).name]
    if sender is Movie:
        instance._media_source_changed = (previous.get('video', instance.video.name) != instance.video.name
                                         or previous.get('source_url', instance.source_url) != instance.source_url)
    if sender is Blog and 'content' in previous:
        register_legacy_images(instance, previous['content'])


@receiver(post_save, dispatch_uid='cleanup-replaced-web-files')
def cleanup_replaced_files(sender, instance, raw=False, update_fields=None, **kwargs):
    if raw or sender._meta.app_label != 'web':
        return
    for name, storage in getattr(instance, '_replaced_files', []):
        delete_stored_file(name, storage=storage)
    instance._replaced_files = []
    if sender is Blog and (update_fields is None or 'content' in update_fields):
        reconcile_images(instance)
    if sender is Movie:
        rows = CinemaRoom.objects.filter(movie=instance)
        if getattr(instance, '_media_source_changed', False):
            Movie.objects.filter(pk=instance.pk).update(duration=0)
            instance.duration=0
            MoviePreference.objects.filter(movie=instance).update(position=0)
        if instance.is_public:
            if getattr(instance, '_media_source_changed', False):
                rows.update(position=0,is_playing=False,revision=models.F('revision')+1)
            else:
                rows.update(revision=models.F('revision')+1)
        else:
            rows.update(movie=None,is_playing=False,position=0,revision=models.F('revision')+1)


@receiver(pre_delete, sender=Blog, dispatch_uid='snapshot-deleted-blog-assets')
def snapshot_blog_images(sender, instance, **kwargs):
    instance._legacy_images = legacy_image_names(instance, instance.content)
    instance._image_ids = list(instance.uploaded_images.values_list('pk', flat=True))
    instance._tag_ids = list(instance.tags.values_list('pk', flat=True))


@receiver(post_delete, dispatch_uid='cleanup-deleted-web-files')
def cleanup_deleted_files(sender, instance, **kwargs):
    if sender._meta.app_label != 'web':
        return
    for field in sender._meta.fields:
        if isinstance(field, models.FileField):
            file = getattr(instance, field.name)
            delete_stored_file(file.name, storage=field.storage)
    if sender is Blog:
        for name in getattr(instance, '_legacy_images', []):
            delete_stored_file(name)
        for key in getattr(instance, '_image_ids', []):
            transaction.on_commit(lambda key=key: discard_unused_image(key))
        keys = getattr(instance, '_tag_ids', [])
        transaction.on_commit(lambda: Tag.objects.filter(pk__in=keys, blog__isnull=True).delete())


@receiver(m2m_changed, sender=Blog.tags.through, dispatch_uid='cleanup-unused-replaced-blog-tags')
def cleanup_removed_tags(sender, instance, action, reverse, pk_set, **kwargs):
    if action == 'pre_clear' and not reverse:
        instance._cleared_tag_ids = list(instance.tags.values_list('pk', flat=True))
    if action not in ('post_remove', 'post_clear'):
        return
    keys = [instance.pk] if reverse else list(pk_set or getattr(instance, '_cleared_tag_ids', []))
    transaction.on_commit(lambda: Tag.objects.filter(pk__in=keys, blog__isnull=True).delete())
