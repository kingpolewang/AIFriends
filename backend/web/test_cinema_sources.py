import base64
import hashlib
import json
import socket
from urllib.parse import parse_qs
from unittest.mock import Mock, patch

from django.test import SimpleTestCase
from web.services.cinema_sources import USER_AGENT, _read, is_playback_page, resolve_playback_page
from web.services.remote_media import RemoteMediaError


class CinemaSourceTests(SimpleTestCase):
    def setUp(self):
        self.dns = patch('socket.getaddrinfo', return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34',443))])
        self.dns.start(); self.addCleanup(self.dns.stop)

    def test_page_detection_keeps_direct_media_and_manual_native(self):
        self.assertTrue(is_playback_page('https://example.com/play/episode'))
        self.assertTrue(is_playback_page('https://example.com/episode.html?sign=fixture'))
        self.assertTrue(is_playback_page('https://example.com/watch', 'page'))
        self.assertFalse(is_playback_page('https://example.com/a.m3u8'))
        self.assertFalse(is_playback_page('https://example.com/stream.php', 'native'))

    @patch('web.services.cinema_sources._read')
    def test_example_site_public_player_request_and_decode(self, read):
        page='https://zhuiying5.cc/play/fixture-1-1.html'
        config='window.MAC_PLAY_CONFIG = {baseKey:"public-fixture",requestUrl:"encoded-fixture",videoTitle:"测试电影"}'
        payload={'jmurl':'https://media.example/stream/playlist.m3u8?sign=fixture','urltype':'m3u8'}
        encoded=base64.b64encode(json.dumps(payload).encode()).decode()[::-1]
        read.side_effect=[(config,page,'text/html'),(json.dumps({'data':encoded}),page,'application/json')]
        with patch('web.services.cinema_sources.time.time', return_value=1234):
            result=resolve_playback_page(page)
        self.assertEqual(result['source_type'],'hls'); self.assertEqual(result['title'],'测试电影')
        self.assertEqual(read.call_args.args[0],'https://zhuiying5.cc/player_api.php')
        form=parse_qs(read.call_args.kwargs['data'].decode())
        expected=hashlib.md5(('public-fixture1234'+USER_AGENT).encode()).hexdigest()
        self.assertEqual(form['token'],[expected]); self.assertEqual(form['url'],['encoded-fixture'])
        self.assertEqual(read.call_args.kwargs['referer'],page)

    @patch('web.services.cinema_sources._read')
    def test_site_error_and_malformed_response_are_actionable(self, read):
        page='https://zhuiying5.cc/play/fixture.html'
        config='MAC_PLAY_CONFIG={baseKey:"fixture",requestUrl:"fixture"}'
        for body in ('{"error":"upstream unavailable"}', '{"data":"not-base64"}', 'null'):
            read.side_effect=[(config,page,'text/html'),(body,page,'application/json')]
            with self.assertRaises(RemoteMediaError): resolve_playback_page(page)

    @patch('web.services.cinema_sources._read')
    def test_public_video_source_and_maccms_encoded_url(self, read):
        page='https://example.com/play/1.html'
        for markup, kind in [('<title>A</title><video><source src="/media/a.webm" type="video/webm"></video>','native'),
                             ('<meta property="og:video" content="https://cdn.example/a.mpd">','dash')]:
            read.return_value=(markup,page,'text/html')
            self.assertEqual(resolve_playback_page(page)['source_type'],kind)
        for flag,value in [(0,'https://cdn.example/a.m3u8'),(1,'https%3A%2F%2Fcdn.example%2Fa.m3u8'),(2,base64.b64encode(b'https%3A%2F%2Fcdn.example%2Fa.m3u8').decode())]:
            read.return_value=('var player_abc='+json.dumps({'url':value,'encrypt':flag}),page,'text/html')
            self.assertEqual(resolve_playback_page(page)['source_type'],'hls')

    @patch('web.services.cinema_sources._read')
    def test_nested_player_stops_at_bounded_depth_and_rejects_private_frame(self, read):
        page='https://example.com/play/1.html'
        read.side_effect=[('<iframe src="/inner.html"></iframe>',page,'text/html'),('<source src="https://cdn.example/a.m3u8">','https://example.com/inner.html','text/html')]
        self.assertEqual(resolve_playback_page(page)['source_type'],'hls')
        read.side_effect=None; read.return_value=('<iframe src="http://127.0.0.1/private"></iframe>',page,'text/html')
        with self.assertRaises(RemoteMediaError): resolve_playback_page(page)
        read.return_value=('<script>throw new Error("never evaluated")</script>',page,'text/html')
        with self.assertRaisesRegex(RemoteMediaError,'未找到'): resolve_playback_page(page)

    @patch('web.services.cinema_sources._read')
    def test_private_media_dns_is_rejected_and_manifest_content_is_detected(self, read):
        page='https://example.com/play/1.html'
        read.return_value=('<video src="http://private.example/movie.mp4"></video>',page,'text/html')
        with patch('socket.getaddrinfo',return_value=[(socket.AF_INET,socket.SOCK_STREAM,6,'',('127.0.0.1',80))]):
            with self.assertRaises(RemoteMediaError): resolve_playback_page(page)
        read.return_value=('#EXTM3U\n#EXT-X-VERSION:3',page,'application/vnd.apple.mpegurl')
        self.assertEqual(resolve_playback_page(page)['source_type'],'hls')

    @patch('web.services.cinema_sources.open_public_url')
    def test_html_wrapped_as_json_string_is_unwrapped_without_eval(self, opening):
        response=Mock(status=200,headers={'Content-Type':'text/html'})
        response.geturl.return_value='https://example.com/play/1.html'
        response.read.return_value=json.dumps('<video src="/a.mp4"></video>').encode()
        opening.return_value.__enter__.return_value=response
        text,_,_=_read('https://example.com/play/1.html',jar=None)
        self.assertTrue(text.startswith('<video'))
        self.assertNotIn('application/json',opening.call_args.kwargs['headers']['Accept'])
        self.assertLessEqual(opening.call_args.kwargs['limit'],2*1024*1024)
