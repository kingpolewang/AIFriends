"""Resolve public playback pages without evaluating third-party JavaScript."""
import base64
import hashlib
import html
import http.cookiejar
import json
import re
import time
from html.parser import HTMLParser
from urllib.parse import unquote, urlencode, urljoin, urlsplit

from web.services.remote_media import RemoteMediaError, open_public_url, public_target

USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36'
PAGE_LIMIT = 2 * 1024 * 1024


def is_playback_page(url, kind='auto'):
    path = urlsplit(str(url or '')).path.lower()
    return kind == 'page' or kind == 'auto' and (path.endswith(('.html', '.htm', '.php')) or '/play/' in path)


def media_kind(url, hint=''):
    path = urlsplit(url).path.lower()
    hint = str(hint).lower()
    for kind, suffixes, hints in (
        ('hls', ('.m3u8',), ('m3u8', 'hls', 'mpegurl')),
        ('dash', ('.mpd',), ('dash', 'mpd')),
        ('flv', ('.flv',), ('flv',)),
        ('mpegts', ('.ts', '.m2ts'), ('mpegts', 'mp2t')),
    ):
        if path.endswith(suffixes) or any(value in hint for value in hints):
            return kind
    return 'native'


class PageMedia(HTMLParser):
    def __init__(self):
        super().__init__()
        self.sources, self.frames, self.title = [], [], ''
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if tag == 'title':
            self.in_title = True
        if tag in ('video', 'source') and data.get('src'):
            self.sources.append((data['src'], data.get('type', '')))
        if tag == 'meta' and data.get('property') in ('og:video', 'og:video:url', 'og:video:secure_url') and data.get('content'):
            self.sources.append((data['content'], ''))
        if tag == 'iframe' and data.get('src'):
            self.frames.append(data['src'])

    def handle_endtag(self, tag):
        if tag == 'title':
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data


def _read(url, *, jar, referer=None, data=None, limit=PAGE_LIMIT):
    headers = {'User-Agent': USER_AGENT, 'Accept': 'application/json' if data is not None else 'text/html,application/xhtml+xml,*/*'}
    if referer:
        headers['Referer'] = referer
    if data is not None:
        headers.update({'Content-Type': 'application/x-www-form-urlencoded', 'X-Requested-With': 'XMLHttpRequest'})
    with open_public_url(url, headers=headers, data=data, method='POST' if data is not None else 'GET',
                         timeout=8, duration=12, limit=limit, cookiejar=jar) as response:
        if response.status >= 400:
            raise RemoteMediaError(f'播放页面访问失败（HTTP {response.status}）')
        text = response.read().decode('utf-8-sig', 'replace')
        if data is None and text.lstrip().startswith('"'):
            try:
                wrapped = json.loads(text)
                if isinstance(wrapped, str):
                    text = wrapped
            except ValueError:
                pass
        return text, response.geturl(), response.headers.get('Content-Type', '')


def _config_strings(text):
    """Read only literal string fields. Never eval JS/functions from a page."""
    values = {}
    for key, value in re.findall(r'\b(baseKey|requestUrl|poster|videoTitle)\s*:\s*("(?:\\.|[^"\\])*")', text):
        try:
            values[key] = json.loads(value)
        except ValueError:
            continue
    return values


def _result(url, page_url, *, hint='', title=''):
    source = public_target(urljoin(page_url, html.unescape(url)))[0]
    return {'source': source, 'source_type': media_kind(source, hint), 'page_url': page_url, 'title': title.strip()[:160]}


def resolve_playback_page(url):
    url = public_target(url, resolve=False)[0]
    jar = http.cookiejar.CookieJar()
    visited = set()
    for _ in range(3):
        if url in visited:
            break
        visited.add(url)
        text, page_url, content_type = _read(url, jar=jar)
        if 'mpegurl' in content_type or text.lstrip().startswith('#EXTM3U'):
            return _result(page_url, page_url, hint='hls')
        if 'dash+xml' in content_type or re.match(r'\s*(?:<\?xml[^>]*>\s*)?<MPD\b', text):
            return _result(page_url, page_url, hint='dash')
        parser = PageMedia()
        parser.feed(text)
        # This site's public player makes this same request using literal page
        # configuration. No account cookies, DRM keys, or arbitrary JS execution.
        if urlsplit(page_url).hostname in ('zhuiying5.cc', 'www.zhuiying5.cc') and 'MAC_PLAY_CONFIG' in text:
            config = _config_strings(text)
            if config.get('baseKey') and config.get('requestUrl'):
                timestamp = str(int(time.time()))
                token = hashlib.md5((config['baseKey'] + timestamp + USER_AGENT).encode()).hexdigest()
                data = urlencode({'url': config['requestUrl'], 'timestamp': timestamp, 'token': token}).encode()
                body, _, _ = _read(urljoin(page_url, '/player_api.php'), jar=jar, referer=page_url, data=data, limit=256 * 1024)
                try:
                    payload = json.loads(body)
                    if payload.get('error'):
                        raise RemoteMediaError('原站未提供可用片源，请在原站确认该视频是否能播放')
                    raw = str(payload.get('data') or '')
                    decoded = json.loads(base64.b64decode(raw[::-1], validate=True).decode('utf-8'))
                    if not isinstance(decoded.get('jmurl'), str) or not decoded['jmurl']:
                        raise ValueError()
                    return _result(decoded['jmurl'], page_url, hint=decoded.get('urltype', ''), title=config.get('videoTitle', parser.title))
                except (ValueError, TypeError, AttributeError, UnicodeError):
                    raise RemoteMediaError('原站播放器返回格式已变化，暂时无法解析片源') from None
        candidates = parser.sources[:12]
        # Common MacCMS JSON configuration, supporting its URL encoding flags.
        for match in list(re.finditer(r'\bplayer_[\w]+\s*=\s*', text))[:4]:
            try:
                config, _ = json.JSONDecoder().raw_decode(text[match.end():].lstrip())
                value = config.get('url', '')
                if str(config.get('encrypt')) == '2':
                    value = base64.b64decode(value, validate=True).decode('utf-8')
                if str(config.get('encrypt')) in ('1', '2'):
                    value = unquote(value)
                candidates.append((value, config.get('from', '')))
            except (ValueError, TypeError, AttributeError, UnicodeError):
                continue
        for candidate, hint in candidates:
            try:
                if not candidate or len(candidate) > 4096:
                    continue
                result = _result(candidate, page_url, hint=hint, title=parser.title)
                if not is_playback_page(result['source']) and (media_kind(result['source'], hint) != 'native' or urlsplit(result['source']).path.lower().endswith(('.mp4','.webm','.ogv','.m4v','.ogg'))):
                    return result
            except RemoteMediaError:
                continue
        if not parser.frames:
            break
        url = public_target(urljoin(page_url, parser.frames[0]), resolve=False)[0]
    raise RemoteMediaError('未找到公开可播放的媒体地址；可改用媒体直链，或在原站打开确认片源。暂不支持需要登录、DRM 或执行未知脚本的解析器')
