from datetime import timedelta
from django.core.management.base import BaseCommand
from django.utils.timezone import now
from web.models.blog import Blog
from web.models.blog_image import BlogImage
from web.services.blog_images import discard_unused_image


class Command(BaseCommand):
    help = 'Report unreferenced blog uploads; --delete explicitly removes old managed uploads.'
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument('--delete', action='store_true')
        parser.add_argument('--older-than-hours', type=int, default=168)

    def handle(self, *args, **options):
        cutoff = now()-timedelta(hours=max(1, options['older_than_hours']))
        count = 0
        for asset in BlogImage.objects.filter(created_at__lt=cutoff).iterator():
            if not Blog.objects.filter(content__contains=asset.file.name).exists():
                count += 1
                self.stdout.write(f'Unused image #{asset.id}: {asset.file.name}')
                if options['delete']:
                    discard_unused_image(asset.pk)
        self.stdout.write(f'{count} unreferenced uploads; mode={"delete" if options["delete"] else "dry-run"}')
