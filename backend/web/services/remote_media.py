"""Bounded public HTTP downloads; DNS answers are pinned to each connection."""
import http.client
import io
import ipaddress
import socket
import ssl
import time
import urllib.parse
import urllib.request
import warnings

from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageOps


class RemoteMediaError(ValueError):
    pass


def public_target(url, resolve=True, *, media_ports=False):
    url = str(url or '').strip()
    if len(url) > 4096 or any(ord(char) < 33 for char in url) or '\\' in url:
        raise RemoteMediaError('链接格式无效')
    try:
        parts = urllib.parse.urlsplit(url)
        if parts.scheme.lower() not in ('http', 'https') or not parts.hostname or parts.username is not None or parts.password is not None:
            raise ValueError()
        host = parts.hostname.encode('idna').decode('ascii').lower().rstrip('.')
        port = parts.port or (443 if parts.scheme.lower() == 'https' else 80)
        trusted_cdn = host.endswith(('.bilivideo.cn', '.bilivideo.com'))
        if port not in (80, 443) and not (media_ports and trusted_cdn and 1024 <= port <= 65535):
            raise ValueError()
    except (ValueError, UnicodeError):
        raise RemoteMediaError('只支持有效的 HTTP/HTTPS 公网链接，不支持账号密码或其他端口') from None
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None and (not literal.is_global or literal.is_multicast or literal.is_reserved):
        raise RemoteMediaError('不支持访问本机、内网或保留地址')
    addresses = []
    if resolve:
        try:
            answers = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError:
            raise RemoteMediaError('链接域名无法解析，请检查地址') from None
        for answer in answers:
            address = answer[4][0]
            parsed_ip = ipaddress.ip_address(address)
            if not parsed_ip.is_global or parsed_ip.is_multicast or parsed_ip.is_reserved:
                raise RemoteMediaError('不支持访问本机、内网或保留地址')
            if address not in addresses:
                addresses.append(address)
        if not addresses:
            raise RemoteMediaError('链接域名没有可用地址')
    authority = f'[{host}]' if ':' in host else host
    if parts.port:
        authority += f':{port}'
    path = urllib.parse.quote(parts.path or '/', safe="/%:@!$&'()*+,;=-._~")
    query = urllib.parse.quote(parts.query, safe="/%?:@!$&'()*+,;=-._~")
    normalized = urllib.parse.urlunsplit((parts.scheme.lower(), authority, path, query, ''))
    return normalized, host, port, addresses


class PublicResponse(io.IOBase):
    def __init__(self, raw, connection, url, limit, deadline, check=None):
        self.raw, self.connection, self.url = raw, connection, url
        self.headers, self.status, self.reason = raw.headers, raw.status, raw.reason
        self.limit, self.deadline, self.check, self.received = limit, deadline, check, 0

    def read(self, size=-1):
        # read1 performs one socket read, so trickling responses cannot prevent
        # the cancellation and elapsed-time checks between chunks.
        if size is None or size < 0:
            chunks = []
            while chunk := self.read(64 * 1024):
                chunks.append(chunk)
            return b''.join(chunks)
        if self.check:
            self.check()
        if time.monotonic() > self.deadline:
            raise RemoteMediaError('远程下载超时，请稍后重试')
        # Never let an unbounded read allocate an unbounded body.
        remaining = self.limit - self.received
        amount = min(size, remaining + 1, 64 * 1024)
        try:
            value = self.raw.read1(amount)
        except (OSError, http.client.HTTPException):
            raise RemoteMediaError('远程下载连接中断，请稍后重试') from None
        self.received += len(value)
        if self.received > self.limit:
            raise RemoteMediaError('远程文件超过允许的大小')
        return value

    def readable(self):
        return True

    def info(self):
        return self.headers

    def geturl(self):
        return self.url

    def close(self):
        if not self.closed:
            self.raw.close()
            self.connection.close()
        super().close()


def open_public_url(url, *, headers=None, data=None, method='GET', timeout=15, limit=10 * 1024 * 1024,
                    duration=40, cookiejar=None, check=None, media_ports=False):
    deadline = time.monotonic() + duration
    request_headers = {key: str(value) for key, value in (headers or {}).items() if key.lower() not in ('host', 'connection', 'accept-encoding', 'proxy-authorization')}
    request_headers.update({'Accept-Encoding': 'identity', 'Connection': 'close'})
    request_headers.setdefault('User-Agent', 'Mozilla/5.0 AgentSpace Media Import')
    for _ in range(6):
        if time.monotonic() > deadline:
            raise RemoteMediaError('远程下载超时，请稍后重试')
        if check:
            check()
        normalized, host, port, addresses = public_target(url, media_ports=media_ports)
        outgoing = urllib.request.Request(normalized, data=data, headers=request_headers, method=method)
        if cookiejar is not None:
            cookiejar.add_cookie_header(outgoing)
        conn = None
        for address in addresses[:4]:
            try:
                if check:
                    check()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise RemoteMediaError('远程下载超时，请稍后重试')
                connection_timeout = min(timeout, remaining)
                if normalized.startswith('https:'):
                    conn = http.client.HTTPSConnection(host, port, timeout=connection_timeout, context=ssl.create_default_context())
                else:
                    conn = http.client.HTTPConnection(host, port, timeout=connection_timeout)
                # HTTPS keeps host as its TLS SNI and certificate verification name.
                conn._create_connection = lambda target, timeout=None, source_address=None, ip=address: socket.create_connection((ip, port), timeout=timeout)
                parsed = urllib.parse.urlsplit(normalized)
                conn.request(method, urllib.parse.urlunsplit(('', '', parsed.path, parsed.query, '')), body=data, headers=dict(outgoing.header_items()))
                raw = conn.getresponse()
                break
            except (OSError, http.client.HTTPException):
                if conn:
                    conn.close()
        else:
            raise RemoteMediaError('无法连接远程服务器，请稍后重试')
        try:
            if cookiejar is not None:
                cookiejar.extract_cookies(raw, outgoing)
            if raw.status in (301, 302, 303, 307, 308):
                location = raw.headers.get('Location')
                if not location:
                    raise RemoteMediaError('远程链接重定向无效')
                target = urllib.parse.urljoin(normalized, location)
                if urllib.parse.urlsplit(target)[:2] != urllib.parse.urlsplit(normalized)[:2]:
                    request_headers = {key: value for key, value in request_headers.items() if key.lower() not in ('authorization', 'cookie')}
                if raw.status == 303 or (raw.status in (301, 302) and method == 'POST'):
                    method, data = 'GET', None
                    request_headers = {key: value for key, value in request_headers.items() if key.lower() not in ('content-type', 'content-length', 'transfer-encoding')}
                raw.close(); conn.close(); url = target
                continue
            length = raw.headers.get('Content-Length')
            if length:
                try:
                    declared_length = int(length)
                except ValueError:
                    raise RemoteMediaError('远程文件大小无效') from None
                if declared_length < 0 or declared_length > limit:
                    raise RemoteMediaError('远程文件超过允许的大小')
            return PublicResponse(raw, conn, normalized, limit, deadline, check)
        except Exception:
            raw.close(); conn.close()
            raise
    raise RemoteMediaError('链接重定向次数过多')


def image_from_url(url, max_bytes=8 * 1024 * 1024):
    with open_public_url(url, limit=max_bytes) as response:
        if response.status != 200:
            raise RemoteMediaError('图片链接无法访问，请使用可直接打开的图片地址')
        data = bytearray()
        while chunk := response.read(64 * 1024):
            data.extend(chunk)
    return image_from_bytes(data, max_bytes=max_bytes)


def image_from_bytes(data, max_bytes=8 * 1024 * 1024):
    if len(data) > max_bytes:
        raise RemoteMediaError('图片不能超过 8MB')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                formats = {'JPEG': ('jpg', 'image/jpeg'), 'PNG': ('png', 'image/png'), 'WEBP': ('webp', 'image/webp'), 'GIF': ('gif', 'image/gif')}
                if image.format not in formats:
                    raise RemoteMediaError('链接须为 JPG、PNG、WEBP 或 GIF 图片，不支持 SVG 或网页地址')
                frames = getattr(image, 'n_frames', 1)
                if frames > 200 or image.width * image.height * frames > 40000000:
                    raise RemoteMediaError('图片分辨率或动画帧数过大，请使用较小图片')
                ext, mime = formats[image.format]
                if frames > 1:
                    for index in range(frames):
                        image.seek(index); image.load()
                    # Preserve validated animations with a fixed image extension and MIME type.
                    output = bytes(data)
                else:
                    image = ImageOps.exif_transpose(image)
                    target = io.BytesIO()
                    if image.format == 'JPEG' or ext == 'jpg':
                        image.convert('RGB').save(target, 'JPEG', quality=92)
                    else:
                        image.save(target, {'png': 'PNG', 'webp': 'WEBP', 'gif': 'GIF'}[ext])
                    output = target.getvalue()
        if len(output) > max_bytes:
            raise RemoteMediaError('图片处理后超过 8MB，请使用较小图片')
        return SimpleUploadedFile(f'remote-image.{ext}', output, content_type=mime)
    except RemoteMediaError:
        raise
    except Exception:
        raise RemoteMediaError('链接内容不是有效图片，或图片数据已损坏') from None
