import time
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from web.services.video_audio_import import cleanup_abandoned_downloads, process_next_import
from web.services.import_inputs import cleanup_private_inputs


class Command(BaseCommand):
    help = 'Process persistent video-to-audio jobs independently of Gunicorn.'
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help='Process at most one job and exit')

    def handle(self, *args, **options):
        self.stdout.write('视频音频导入服务已启动')
        last_cleanup = 0
        try:
            while True:
                close_old_connections()
                if time.monotonic() - last_cleanup > 300:
                    cleanup_abandoned_downloads()
                    cleanup_private_inputs()
                    last_cleanup = time.monotonic()
                processed = process_next_import()
                if options['once']:
                    return
                if not processed:
                    time.sleep(2)
        except KeyboardInterrupt:
            self.stdout.write('视频导入服务已停止；中断任务会过期并可重试')
