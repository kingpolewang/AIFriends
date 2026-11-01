"""Private, short-lived inputs for a single video import; never public media."""
import os
import re
import shutil
import time
import uuid
import logging
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.views.decorators.debug import sensitive_variables

from web.services.remote_media import RemoteMediaError, image_from_bytes

COOKIE_MAX_BYTES = 128 * 1024
COVER_MAX_BYTES = 8 * 1024 * 1024
ACTIVE_IMPORTS = ('queued', 'analyzing', 'downloading', 'converting')
logger = logging.getLogger(__name__)


def validate_private_root(value):
    base = Path(getattr(settings, 'BASE_DIR', Path(settings.MEDIA_ROOT).parent))
    root = Path(value).resolve()
    # A configuration mistake must not expose Cookie files through static/media.
    public_roots = [Path(settings.MEDIA_ROOT), base / 'static']
    if getattr(settings, 'STATIC_ROOT', None):
        public_roots.append(Path(settings.STATIC_ROOT))
    if any(root == public.resolve() or root.is_relative_to(public.resolve()) for public in public_roots):
        raise RemoteMediaError('导入私有目录不能位于公开的 media 或 static 目录内，请联系管理员')
    return root


def private_root():
    base = Path(getattr(settings, 'BASE_DIR', Path(settings.MEDIA_ROOT).parent))
    return validate_private_root(getattr(settings, 'MEDIA_IMPORT_PRIVATE_DIR', base / 'private' / 'media-imports'))


def input_directory(job_id):
    root = private_root()
    directory = root / str(uuid.UUID(str(job_id)))
    if directory.is_symlink() or directory.resolve().parent != root:
        raise RemoteMediaError('导入私有目录无效，请联系管理员')
    return directory


def discard_inputs(job_id):
    try:
        directory = input_directory(job_id)
        # Check the exact absolute directory before any recursive deletion.
        if directory.resolve().parent == private_root() and directory.is_dir():
            shutil.rmtree(directory)
        return True
    except (OSError, RemoteMediaError):
        logger.warning('无法清理视频导入私有输入，任务 %s，将在后台再次尝试', job_id)
        return False


@sensitive_variables()
def cookie_cipher():
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        raise RemoteMediaError('服务器缺少 Cookie 加密依赖，请管理员安装 requirements-media.txt') from None
    root = private_root()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = root / '.cookie-key'
    if path.is_symlink():
        raise RemoteMediaError('Cookie 加密配置无效，请联系管理员')
    if not path.exists():
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(descriptor, 'wb') as stream:
                stream.write(Fernet.generate_key())
    # A competing process may have created the file and not yet written its
    # 44-byte key. Wait briefly; never replace an existing (even damaged) key.
    for _ in range(25):
        with path.open('rb') as stream:
            key = stream.read(45)
        if len(key) == 44:
            try:
                return Fernet(key)
            except ValueError:
                break
        if len(key) > 44:
            break
        time.sleep(.02)
    raise RemoteMediaError('Cookie 加密配置无效，请联系管理员')


def cookie_domain_matches(domain, source_url):
    host = (urlsplit(source_url).hostname or '').lower().rstrip('.')
    base = domain.lower().lstrip('.').rstrip('.')
    if host in ('b23.tv', 'bilibili.com') or host.endswith(('.b23.tv', '.bilibili.com')):
        return base == 'bilibili.com' or base.endswith('.bilibili.com')
    # Export only cookies belonging to the video site, rather than an entire
    # browser profile; ordinary parent-domain cookies remain valid for its APIs.
    if base in {'com', 'net', 'org', 'cn', 'co.uk', 'com.cn', 'net.cn', 'org.cn', 'com.hk', 'com.tw', 'co.jp', 'com.au', 'co.nz'}:
        return False
    return bool('.' in base and (host == base or host.endswith('.' + base)))


@sensitive_variables()
def normalize_cookies(value, source_url):
    if isinstance(value, bytes):
        if len(value) > COOKIE_MAX_BYTES:
            raise RemoteMediaError('Cookie 文件不能超过 128KB')
        try:
            text = value.decode('utf-8-sig')
        except UnicodeDecodeError:
            raise RemoteMediaError('Cookie 文件需要使用 UTF-8 编码') from None
    else:
        text = str(value or '').lstrip('\ufeff')
    if len(text.encode('utf-8')) > COOKIE_MAX_BYTES:
        raise RemoteMediaError('Cookie 内容不能超过 128KB')
    lines = text.replace('\r\n', '\n').replace('\r', '\n').strip('\n').split('\n')
    if not lines or lines[0].strip() not in ('# Netscape HTTP Cookie File', '# HTTP Cookie File'):
        raise RemoteMediaError('请提供 Netscape 格式的 cookies.txt，保留文件头及制表符；不支持 JSON 或 Cookie 请求头')
    output, usable = ['# Netscape HTTP Cookie File'], 0
    for line in lines[1:]:
        if not line.strip() or (line.startswith('#') and not line.startswith('#HttpOnly_')):
            continue
        if any(ord(char) < 32 and char != '\t' for char in line):
            raise RemoteMediaError('Cookie 内容包含无效控制字符')
        parts = line.split('\t')
        if len(parts) != 7:
            raise RemoteMediaError('Cookie 每行应包含 7 列，并使用制表符分隔；请重新导出原始文件')
        domain, subdomains, path, secure, expires, name, cookie_value = parts
        if any(ord(char) < 32 or ord(char) > 126 for char in cookie_value):
            raise RemoteMediaError('Cookie 值包含无效字符，请使用扩展导出的原始文件')
        domain = domain.removeprefix('#HttpOnly_')
        if not re.fullmatch(r'\.?[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+', domain) or not cookie_domain_matches(domain, source_url):
            raise RemoteMediaError('Cookie 包含与视频站点不匹配的域名，请仅导出当前视频网站的 Cookie')
        if subdomains not in ('TRUE', 'FALSE') or secure not in ('TRUE', 'FALSE') or (subdomains == 'TRUE') != domain.startswith('.'):
            raise RemoteMediaError('Cookie 域名标记或安全标记无效，请重新导出 Netscape 格式')
        if not path.startswith('/') or len(path) > 2048 or not re.fullmatch(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+", name):
            raise RemoteMediaError('Cookie 路径或名称格式无效，请重新导出')
        if expires and not re.fullmatch(r'\d{1,12}(?:\.\d{1,6})?', expires):
            raise RemoteMediaError('Cookie 过期时间格式无效，请重新导出')
        expiry = int(float(expires or 0))
        if expiry and expiry <= time.time():
            continue
        # Normalize decimals and session cookies for yt-dlp/MozillaCookieJar.
        parts[4] = str(expiry)
        if cookie_value:
            usable += 1
        output.append('\t'.join(parts))
        if len(output) > 501:
            raise RemoteMediaError('Cookie 条目过多，请仅导出当前视频网站的 Cookie')
    if not usable:
        raise RemoteMediaError('Cookie 未包含可用条目或已经全部过期，请登录视频网站后重新导出')
    return ('\n'.join(output) + '\n').encode('utf-8')


@sensitive_variables()
def request_cookies(request, source_url):
    file = request.FILES.get('cookie_file')
    text = request.data.get('cookie_text', '')
    if file and str(text or '').strip():
        raise RemoteMediaError('Cookie 文件和粘贴内容请选择一种提交')
    if file:
        if file.size > COOKIE_MAX_BYTES:
            raise RemoteMediaError('Cookie 文件不能超过 128KB')
        return normalize_cookies(file.read(COOKIE_MAX_BYTES + 1), source_url)
    return normalize_cookies(text, source_url) if str(text or '').strip() else None


@sensitive_variables()
def store_inputs(job, cookies=None, cover=None):
    if cookies is None and cover is None:
        return
    directory = input_directory(job.id)
    directory.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.mkdir(mode=0o700, exist_ok=True)
    if cookies is not None:
        encrypted = cookie_cipher().encrypt(cookies)
        path = directory / 'cookies.enc'
        with path.open('xb') as stream:
            stream.write(encrypted)
        path.chmod(0o600)
    if cover is not None:
        path = directory / 'cover.bin'
        with path.open('xb') as stream:
            stream.write(cover.read())
        path.chmod(0o600)


@sensitive_variables()
def read_cookies(job):
    if not job.cookie_supplied:
        return None
    path = input_directory(job.id) / 'cookies.enc'
    try:
        if path.stat().st_size > COOKIE_MAX_BYTES * 2:
            raise RemoteMediaError('本次 Cookie 数据无效，请重新提交')
        ttl = max(1, int(getattr(settings, 'MEDIA_IMPORT_INPUT_TTL', 86400)))
        content = cookie_cipher().decrypt(path.read_bytes(), ttl=ttl)
    except RemoteMediaError:
        raise
    except Exception:
        raise RemoteMediaError('本次 Cookie 已清理、过期或无法解密，请重新上传后重试') from None
    return normalize_cookies(content, job.source_url)


def read_cover(job):
    if not job.cover_uploaded:
        return None
    path = input_directory(job.id) / 'cover.bin'
    try:
        with path.open('rb') as file:
            return image_from_bytes(file.read(COVER_MAX_BYTES + 1))
    except OSError:
        raise RemoteMediaError('本地封面已清理或无法读取，请重新选择封面后重试') from None


def cleanup_private_inputs():
    from datetime import timedelta
    from django.utils.timezone import now
    from web.models.media_import import MediaImportJob
    cutoff = now() - timedelta(seconds=max(1, int(getattr(settings, 'MEDIA_IMPORT_INPUT_TTL', 86400))))
    expired = MediaImportJob.objects.filter(status__in=ACTIVE_IMPORTS, created_at__lt=cutoff)
    expired.update(status='failed', message='任务等待过久，临时输入已过期，请重新提交', finished_at=now(), updated_at=now())
    root = private_root()
    if not root.is_dir():
        return
    for directory in root.iterdir():
        try:
            if not directory.is_dir() or directory.is_symlink():
                continue
            key = uuid.UUID(directory.name)
            state = MediaImportJob.objects.filter(pk=key).values_list('status', flat=True).first()
            if (state is None and directory.stat().st_mtime < time.time() - 3600) or (state is not None and state not in ACTIVE_IMPORTS):
                discard_inputs(key)
        except (ValueError, OSError):
            continue
