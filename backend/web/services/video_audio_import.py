"""Durable database queue worker; temporary downloads never become public files."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
import logging
from importlib.metadata import version, PackageNotFoundError
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

from django.conf import settings
from django.core.files import File
from django.db import transaction
from django.utils.timezone import now
from django.views.decorators.debug import sensitive_variables

from web.models.media_import import MediaImportJob
from web.models.music import Song
from web.services.remote_media import RemoteMediaError, image_from_url, open_public_url, public_target
from web.services.import_inputs import discard_inputs, read_cookies, read_cover, validate_private_root

ACTIVE = ('analyzing', 'downloading', 'converting')
MEDIA_CONTAINERS = 'aac,flac,mp3,mov,mp4,m4a,3gp,3g2,mj2,ogg,wav,matroska,webm,mpegts,mpeg'


class ImportCancelled(Exception):
    pass


def media_limit(name, default):
    return max(1, int(getattr(settings, name, default)))


def work_directory():
    return validate_private_root(getattr(settings, 'MEDIA_IMPORT_WORK_DIR', Path(settings.MEDIA_ROOT).parent / 'var' / 'media-imports'))


def cleanup_abandoned_downloads():
    """Remove only our expired job directories, including leftovers after a kill."""
    root = work_directory()
    if not root.is_dir():
        return
    cutoff = time.time() - max(3600, media_limit('MEDIA_IMPORT_MAX_SECONDS', 1200) + 600)
    for directory in root.glob('aifriends-video-*'):
        try:
            if directory.is_symlink() or not directory.is_dir():
                continue
            target = directory.resolve()
            # Validate the exact absolute target before recursive deletion.
            if target.parent == root and target.stat().st_mtime < cutoff:
                shutil.rmtree(target)
        except OSError:
            # A running process or filesystem permissions can temporarily hold a
            # directory open; leave it for the next cleanup pass.
            continue


def executable(name):
    location = str(getattr(settings, 'MEDIA_IMPORT_FFMPEG_LOCATION', '') or '').strip()
    if location:
        path = Path(location)
        if path.is_file():
            path = path.parent
        candidate = path / (f'{name}.exe' if os.name == 'nt' else name)
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(name)
    if not found:
        raise RemoteMediaError('服务器尚未安装 FFmpeg/ffprobe，请联系管理员完成配置')
    return found


class JobController:
    def __init__(self, job):
        self.job, self.started, self.last_check, self.last_update = job, time.monotonic(), 0, 0
        self.last_heartbeat = self.started

    def check(self, force=False):
        clock = time.monotonic()
        if clock - self.started > media_limit('MEDIA_IMPORT_MAX_SECONDS', 1200):
            raise RemoteMediaError('任务处理超时，请使用较短视频或稍后重试')
        if force or clock - self.last_check >= .25:
            state = MediaImportJob.objects.filter(pk=self.job.id).values('status', 'cancel_requested', 'run_token').first()
            self.last_check = clock
            if not state or state['cancel_requested'] or state['status'] not in ACTIVE or state['run_token'] != self.job.run_token:
                raise ImportCancelled()
            if clock - self.last_heartbeat >= 30:
                if not MediaImportJob.objects.filter(pk=self.job.id, run_token=self.job.run_token,
                        status__in=ACTIVE, cancel_requested=False).update(lease_expires_at=now() + timedelta(minutes=10)):
                    raise ImportCancelled()
                self.last_heartbeat = clock

    def update(self, force=False, **values):
        self.check()
        clock = time.monotonic()
        if not force and clock - self.last_update < 1:
            return
        updated = MediaImportJob.objects.filter(pk=self.job.id, run_token=self.job.run_token, status__in=ACTIVE, cancel_requested=False).update(
            **values, updated_at=now(), lease_expires_at=now() + timedelta(minutes=10))
        if not updated:
            raise ImportCancelled()
        self.last_update = clock


def protected_youtube_dl(options, controller):
    try:
        import yt_dlp
        from yt_dlp.networking.common import RequestHandler, Response
        from yt_dlp.networking.exceptions import HTTPError, TransportError
    except ImportError:
        raise RemoteMediaError('服务器尚未安装 yt-dlp，请联系管理员安装视频导入依赖') from None

    class PublicOnlyRH(RequestHandler):
        _SUPPORTED_URL_SCHEMES = ('http', 'https')

        def _check_extensions(self, extensions):
            for key in ('cookiejar', 'timeout', 'keep_header_casing', 'legacy_ssl'):
                extensions.pop(key, None)

        def _send(self, request):
            try:
                raw = open_public_url(request.url, method=request.method, data=request.data,
                    headers=self._get_headers(request), cookiejar=request.extensions.get('cookiejar') or self.cookiejar,
                    timeout=request.extensions.get('timeout') or self.timeout,
                    limit=media_limit('MEDIA_IMPORT_MAX_BYTES', 100 * 1024 * 1024), duration=180, check=controller.check,
                    media_ports=True)
                result = Response(raw, raw.url, dict(raw.headers.items()), raw.status, raw.reason)
                if raw.status >= 400:
                    raise HTTPError(result)
                return result
            except (RemoteMediaError, OSError) as error:
                raise TransportError(str(error)) from None

    class PublicYoutubeDL(yt_dlp.YoutubeDL):
        def build_request_director(self, handlers, preferences=None):
            # No fallback handler may bypass public-IP validation or DNS pinning.
            return super().build_request_director([PublicOnlyRH], [])

    return PublicYoutubeDL(options)


def probe_audio(path):
    process = subprocess.run([executable('ffprobe'), '-v', 'error', '-protocol_whitelist', 'file,pipe',
        '-format_whitelist', MEDIA_CONTAINERS,
        '-show_entries', 'stream=codec_type:format=duration', '-of', 'json', str(path)],
        capture_output=True, text=True, timeout=25, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if process.returncode:
        raise RemoteMediaError('下载内容无法识别为有效音视频')
    data = json.loads(process.stdout)
    if not any(stream.get('codec_type') == 'audio' for stream in data.get('streams', [])):
        raise RemoteMediaError('视频中没有可提取的音轨')
    duration = float(data.get('format', {}).get('duration') or 0)
    if not 0 < duration <= media_limit('MEDIA_IMPORT_MAX_DURATION', 3600):
        raise RemoteMediaError('视频时长无法确认或超过允许时长，请使用较短的视频')
    return duration


def convert_audio(source, target, duration, controller):
    progress_path, error_path = target.with_suffix('.progress'), target.with_suffix('.log')
    with progress_path.open('wb') as progress, error_path.open('wb') as errors:
        process = subprocess.Popen([executable('ffmpeg'), '-nostdin', '-y', '-hide_banner', '-loglevel', 'error',
            '-protocol_whitelist', 'file,pipe', '-format_whitelist', MEDIA_CONTAINERS,
            '-i', str(source), '-map', '0:a:0', '-vn', '-map_metadata', '-1',
            '-c:a', 'libmp3lame', '-b:a', '192k', '-progress', 'pipe:1', str(target)],
            stdin=subprocess.DEVNULL, stdout=progress, stderr=errors, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        try:
            while process.poll() is None:
                controller.check()
                if target.exists() and target.stat().st_size > media_limit('MEDIA_IMPORT_MAX_BYTES', 100 * 1024 * 1024):
                    raise RemoteMediaError('转换后的音频超过允许大小')
                with progress_path.open('rb') as status:
                    status.seek(max(0, progress_path.stat().st_size - 8192))
                    matches = re.findall(rb'out_time_us=(\d+)', status.read())
                if matches:
                    fraction = min(1, int(matches[-1]) / 1000000 / duration)
                    controller.update(progress=90 + round(8 * fraction), status='converting', message='正在转换为 MP3')
                time.sleep(.25)
            controller.check(force=True)
            if process.returncode or not target.exists() or not target.stat().st_size:
                raise RemoteMediaError('音轨转换失败，请确认视频包含可解码音频')
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill(); process.wait(timeout=5)


def extract_video_info(ydl, url):
    try:
        return ydl.extract_info(url, download=False)
    except Exception as error:
        parts = urlsplit(url)
        match = re.fullmatch(r'/video/(BV[A-Za-z0-9]+)/*', parts.path)
        if parts.hostname not in ('www.bilibili.com', 'bilibili.com') or not match or 'unable to extract initial state' not in str(error).lower():
            raise
        # Some Bilibili pages omit the HTML bootstrap data expected by yt-dlp.
        # Use its same authenticated, protected request transport and signing
        # implementation for the platform's metadata/playback APIs instead.
        bvid = match.group(1)
        extractor = ydl.get_info_extractor('BiliBili')
        headers = {'Referer': url, 'Origin': 'https://www.bilibili.com'}
        response = extractor._download_json('https://api.bilibili.com/x/web-interface/view', bvid, query={'bvid': bvid}, headers=headers)
        if response.get('code') != 0:
            code = response.get('code')
            if code in (-101, -403):
                raise RemoteMediaError('B站要求登录或当前账号没有该视频权限，请重新确认账号及 Cookie')
            if code in (-352, -412):
                raise RemoteMediaError('B站风控限制了此请求，请稍后重试并检查服务器网络')
            raise RemoteMediaError('B站未返回有效视频信息，视频可能已删除、不可用或受地区限制')
        data = response.get('data') or {}
        try:
            page = int(parse_qs(parts.query).get('p', ['1'])[0])
            pages = data.get('pages') or [{'cid': data['cid']}]
            if not 1 <= page <= len(pages):
                raise ValueError()
            cid = pages[page-1]['cid']
        except (TypeError, ValueError, KeyError):
            raise RemoteMediaError('B站视频分P编号或音轨信息无效') from None
        play = extractor._download_playinfo(bvid, cid, headers=headers)
        formats = extractor.extract_formats(play)
        if not formats:
            raise RemoteMediaError('B站没有向当前账号提供可下载音轨，请检查视频权限')
        return {'id': bvid, 'title': data.get('title') or bvid, 'uploader': (data.get('owner') or {}).get('name'),
                'thumbnail': data.get('pic'), 'duration': (pages[page-1].get('duration') or data.get('duration')),
                'formats': formats, 'http_headers': headers, 'extractor': 'BiliBili', 'webpage_url': url}


@sensitive_variables()
def perform_import(job):
    controller = JobController(job)
    controller.check(force=True)
    executable('ffmpeg'); executable('ffprobe')
    max_bytes = media_limit('MEDIA_IMPORT_MAX_BYTES', 100 * 1024 * 1024)
    max_duration = media_limit('MEDIA_IMPORT_MAX_DURATION', 3600)

    def download_progress(data):
        controller.check()
        downloaded = max(0, int(data.get('downloaded_bytes') or 0))
        total = max(0, int(data.get('total_bytes') or data.get('total_bytes_estimate') or 0))
        if downloaded > max_bytes or total > max_bytes:
            raise RemoteMediaError('视频音轨超过允许大小，请使用较短视频')
        progress = min(88, 5 + round(downloaded / total * 83)) if total else 5
        controller.update(status='downloading', progress=progress, downloaded_bytes=downloaded, total_bytes=total,
            eta_seconds=max(0, int(data['eta'])) if data.get('eta') is not None else None, message='正在下载视频音轨')

    def match_filter(info, *, incomplete=False):
        controller.check()
        if info.get('is_live') or info.get('live_status') == 'is_live':
            return '不支持直播地址，请使用已发布的视频'
        if info.get('duration') and float(info['duration']) > max_duration:
            return '视频时长超过允许范围'
        return None

    class QuietLogger:
        def debug(self, *args): pass
        def warning(self, *args): pass
        def error(self, *args): pass

    work_root = work_directory()
    work_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='aifriends-video-', dir=work_root) as folder:
        directory = Path(folder).resolve()
        if directory.parent != work_root:
            raise RemoteMediaError('临时工作目录无效，请联系管理员')
        options = {'format': 'bestaudio[protocol^=http]/bestaudio[protocol=m3u8_native]/best[protocol^=http]/best[protocol=m3u8_native]',
            'outtmpl': str(directory / 'source.%(ext)s'), 'noplaylist': True, 'playlistend': 1,
            'max_filesize': max_bytes, 'socket_timeout': 20, 'retries': 3, 'fragment_retries': 3, 'extractor_retries': 2,
            'sleep_interval_requests': 2, 'hls_prefer_native': True, 'fixup': 'never', 'postprocessors': [],
            'progress_hooks': [download_progress], 'match_filter': match_filter,
            'http_headers': {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0.0.0 Safari/537.36',
                             'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8', 'Referer': job.source_url},
            'quiet': True, 'no_warnings': True, 'logger': QuietLogger(), 'proxy': '', 'cachedir': False,
            'concurrent_fragment_downloads': 1, 'enable_file_urls': False, 'writethumbnail': False}
        cookies = read_cookies(job)
        local_cover = read_cover(job)
        if cookies is not None:
            copied = directory / 'cookies.txt'
            copied.write_bytes(cookies); copied.chmod(0o600)
            options['cookiefile'] = str(copied)
        public_target(job.source_url)
        with protected_youtube_dl(options, controller) as ydl:
            info = extract_video_info(ydl, job.source_url)
            if not isinstance(info, dict) or info.get('_type') in ('playlist', 'multi_video'):
                raise RemoteMediaError('请提供单个视频链接，不支持整张播放列表')
            rejection = match_filter(info)
            if rejection:
                raise RemoteMediaError(rejection)
            controller.update(force=True, title=job.title or str(info.get('title') or '视频音频')[:120], progress=5, message='视频解析完成，准备下载')
            ydl.process_ie_result(info, download=True)
        controller.check(force=True)
        suffixes = {'.mp3', '.m4a', '.m4s', '.mp4', '.webm', '.opus', '.ogg', '.aac', '.wav', '.flac', '.mkv', '.ts', '.mpeg'}
        files = [path for path in directory.glob('source.*') if path.suffix.lower() in suffixes and path.is_file() and not path.is_symlink()]
        if len(files) != 1 or files[0].resolve().parent != directory or files[0].stat().st_size > max_bytes:
            raise RemoteMediaError('未取得可用音频文件，可能超过大小限制或平台暂不支持此视频')
        duration = probe_audio(files[0])
        controller.update(force=True, status='converting', progress=90, eta_seconds=None, message='正在转换为 MP3')
        output = directory / 'result.mp3'
        convert_audio(files[0], output, duration, controller)
        if output.stat().st_size > max_bytes:
            raise RemoteMediaError('转换后的音频超过允许大小')
        cover, cover_note = local_cover, ''
        cover_url = job.cover_url or info.get('thumbnail')
        if cover is None and job.cover_url and job.cover_as_url:
            cover = job.cover_url
        elif cover is None and cover_url:
            try:
                cover = image_from_url(cover_url)
            except Exception:
                cover_note = '；封面未导入，可稍后编辑添加'
        controller.check(force=True)
        song = Song(uploader=job.owner, title=job.title or str(info.get('title') or '视频音频')[:120],
            artist=job.artist or str(info.get('artist') or info.get('uploader') or '未知艺术家')[:120],
            album=job.album, genre=job.genre, duration=round(duration))
        saved_files = []
        try:
            with transaction.atomic():
                current = MediaImportJob.objects.select_for_update().get(pk=job.id, run_token=job.run_token, status__in=ACTIVE, cancel_requested=False)
                with output.open('rb') as source:
                    song.audio.save('imported.mp3', File(source), save=False)
                saved_files.append(song.audio)
                if isinstance(cover, str):
                    song.cover = cover
                elif cover:
                    song.cover.save(cover.name, cover, save=False); saved_files.append(song.cover)
                song.save()
                current.status, current.progress, current.song = 'succeeded', 100, song
                current.message, current.finished_at, current.updated_at = f'已加入音乐库{cover_note}', now(), now()
                current.save(update_fields=['status', 'progress', 'song', 'message', 'finished_at', 'updated_at'])
        except Exception:
            for field in saved_files:
                field.storage.delete(field.name)
            raise
        return song


def import_error_message(error, job):
    code = import_error_code(error)
    explanations = {
        'LOGIN': '平台要求登录，请重新登录视频平台并导出当前站点 Cookie',
        'FORMAT': '未找到可下载音轨，请检查视频权限、更新 yt-dlp 后重试',
        'DNS': '服务器无法解析视频平台域名，请检查服务器 DNS 配置和网络，Cookie 无法解决此问题',
        'NETWORK': '服务器连接视频平台失败，请检查出站网络或稍后重试',
        'RISK_CONTROL': '平台触发风控（412 / -352 / -412），请稍后重试；有效 Cookie 也可能受服务器 IP 限制',
        'EXTRACTOR': '视频解析器或请求组件不兼容，请管理员更新 yt-dlp 及 requirements-media.txt 后重启视频处理进程',
        'NETWORK_POLICY': '媒体源未通过网络安全校验，请管理员检查该平台的 CDN 地址和端口兼容性',
    }
    if code in explanations:
        return explanations[code]
    if isinstance(error, RemoteMediaError):
        return str(error)
    text = str(error).lower()
    if any(word in text for word in ('sign in', 'login required', 'not logged in', 'cookies are no longer valid', '需要登录', '账号未登录')):
        return '平台要求重新登录，请在视频站点登录后重新导出 Cookie，再在重试表单中提交'
    if any(word in text for word in ('http error 401', 'http error 403', 'http error 412', 'status 401', 'status 403', 'status 412')):
        return '平台拒绝了下载请求：可能是登录状态失效、账号权限或服务器 IP 限制，请重新导出 Cookie 后重试'
    if 'unsupported url' in text:
        return 'yt-dlp 暂不支持此视频链接，请检查是否为单个视频的完整网址'
    if 'requested format' in text or 'no video formats' in text:
        return '未找到可下载的音轨，可能受视频权限或格式限制，请换一个视频或联系管理员更新 yt-dlp'
    if 'timeout' in text or 'timed out' in text or 'unable to download' in text:
        return '解析或下载连接失败，请稍后重试；如仍失败，请检查服务器到视频平台的网络连接'
    return ('音轨提取失败，请将任务编号与解析器版本提供给管理员检查。已使用本次 Cookie，不会自动改用其他账号凭据'
            if job.cookie_supplied else '音轨提取失败。需要登录的视频请提供当前站点 Cookie；也请检查解析器版本和网络')


def import_error_code(error):
    text = str(error).lower()
    groups = [
        ('DNS', ('域名无法解析','getaddrinfo','name or service not known','name resolution')),
        ('RISK_CONTROL', ('http error 412','status 412','-352','-412','video info: 352','rate limit','风控')),
        ('LOGIN', ('login required','not logged in','-101','cookies are no longer valid','需要登录')),
        ('FORBIDDEN', ('http error 401','http error 403','status 403','status 401')),
        ('EXTRACTOR', ('no supporting handlers','unsupportedrequest','unsupported request','unable to extract','unsupported url','no module named')),
        ('FORMAT', ('requested format','no video formats','没有可提取的音轨')),
        ('NETWORK_POLICY', ('其他端口','不支持访问本机','不支持访问本机、内网','不支持账号密码')),
        ('NETWORK', ('timeout','timed out','无法连接远程服务器','连接中断','unable to download')),
    ]
    return next((code for code, patterns in groups if any(pattern in text for pattern in patterns)), 'VALIDATION' if isinstance(error, RemoteMediaError) else 'OTHER')


def process_next_import():
    stale = MediaImportJob.objects.filter(status__in=ACTIVE, lease_expires_at__lt=now())
    stale_ids = list(stale.values_list('id', flat=True))
    for key in stale_ids:
        if MediaImportJob.objects.filter(pk=key, status__in=ACTIVE, lease_expires_at__lt=now()).update(
                status='failed', message='后台处理已中断，请重试', finished_at=now(), updated_at=now()):
            discard_inputs(key)
    job = MediaImportJob.objects.filter(status='queued', cancel_requested=False).order_by('created_at').first()
    if not job:
        return False
    token = uuid.uuid4()
    try:
        extractor_version = version('yt-dlp')[:64]
    except PackageNotFoundError:
        extractor_version = 'not-installed'
    if not MediaImportJob.objects.filter(pk=job.id, status='queued', cancel_requested=False).update(
        status='analyzing', run_token=token, progress=1, message='正在解析视频', extractor_version=extractor_version,
        error_code='', lease_expires_at=now() + timedelta(minutes=10), updated_at=now()):
        return True
    job.refresh_from_db()
    try:
        perform_import(job)
    except (ImportCancelled, MediaImportJob.DoesNotExist):
        MediaImportJob.objects.filter(pk=job.id, run_token=token, status__in=ACTIVE).update(status='cancelled', message='已取消任务', finished_at=now(), updated_at=now())
    except Exception as error:
        message = import_error_message(error, job)
        code = import_error_code(error)
        logging.getLogger(__name__).warning('视频提取失败 job=%s code=%s yt_dlp=%s exception=%s', job.id, code, extractor_version, type(error).__name__)
        MediaImportJob.objects.filter(pk=job.id, run_token=token, status__in=ACTIVE).update(status='failed', error_code=code, message=message[:300], finished_at=now(), updated_at=now())
    finally:
        status = MediaImportJob.objects.filter(pk=job.id).values_list('status', flat=True).first()
        if status not in ACTIVE:
            discard_inputs(job.id)
    return True
