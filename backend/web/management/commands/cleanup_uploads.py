"""Audit legacy/untracked uploads without deleting current content."""
from datetime import timedelta
from pathlib import Path, PurePosixPath
from django.conf import settings
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand
from django.utils.timezone import now, is_naive, make_aware
from web.views.utils.photo import delete_stored_file, file_is_referenced, PROTECTED_FILE_NAMES

ROOTS = ('user/photos', 'user/backgrounds', 'character/photos', 'character/backgrounds_images',
         'blog/cover', 'blog/content', 'music/audio', 'music/covers', 'music/playlists', 'cinema/videos', 'cinema/covers')


class Command(BaseCommand):
    help = 'Preview old unreferenced uploads. Add --delete only after checking the report.'
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument('--delete', action='store_true')
        parser.add_argument('--older-than-hours', type=int, default=168)
        parser.add_argument('--limit', type=int, default=2000)

    def handle(self, *args, **options):
        cutoff = now()-timedelta(hours=max(1,options['older_than_hours']))
        pending, visited, inspected, unused = list(ROOTS), set(), 0, 0
        limit = min(50000,max(1,options['limit']))
        while pending and inspected < limit and len(visited) < limit:
            folder = pending.pop()
            if folder in visited or '..' in PurePosixPath(folder).parts:
                continue
            visited.add(folder)
            try:
                try:
                    path = Path(default_storage.path(folder)).resolve()
                    if not path.is_relative_to(Path(settings.MEDIA_ROOT).resolve()):
                        continue
                except NotImplementedError:
                    pass
                directories, files = default_storage.listdir(folder)
            except (OSError, ValueError):
                continue
            pending.extend(f'{folder}/{name}' for name in directories if '/' not in name and '\\' not in name)
            for name in files:
                if inspected >= limit:
                    break
                inspected += 1
                key = f'{folder}/{name}'
                if name in ('.','..') or '/' in name or '\\' in name or key in PROTECTED_FILE_NAMES:
                    continue
                try:
                    modified = default_storage.get_modified_time(key)
                    if is_naive(modified):
                        modified=make_aware(modified)
                    if modified >= cutoff or file_is_referenced(key):
                        continue
                except (OSError, ValueError, NotImplementedError):
                    continue
                unused += 1
                self.stdout.write(f'Unused: {key}')
                if options['delete']:
                    if delete_stored_file(key):
                        from web.models.blog_image import BlogImage
                        BlogImage.objects.filter(file=key).delete()
                if inspected >= limit:
                    break
        self.stdout.write(f'Inspected={inspected}, unused={unused}, mode={"delete" if options["delete"] else "dry-run"}')
