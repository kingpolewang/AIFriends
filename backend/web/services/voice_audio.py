"""Prepare uploaded voice samples locally, with bounded decoding and cleanup."""
import base64
import io
import os
import shutil
import subprocess
import tempfile
import wave
from array import array
from contextlib import contextmanager
from pathlib import Path

from django.conf import settings
from django.views.decorators.debug import sensitive_variables

MAX_AUDIO_SIZE = 100 * 1024 * 1024
MAX_AUDIO_DURATION = 300
SAMPLE_SECONDS = 30
REALTIME_MIN_SAMPLE_RATE = 24000
WAV_DATA_PREFIX = 'data:audio/wav;base64,'
CONTAINERS = 'aac,flac,mp3,mov,mp4,m4a,3gp,3g2,mj2,ogg,wav,matroska,webm'


class VoiceAudioError(ValueError):
    def __init__(self, message, code='invalid_audio', status=400):
        super().__init__(message)
        self.code, self.status = code, status


def _ffmpeg():
    location = (os.getenv('VOICE_FFMPEG_LOCATION') or str(getattr(settings, 'MEDIA_IMPORT_FFMPEG_LOCATION', '') or '')).strip()
    if location:
        path = Path(location)
        candidate = path if path.is_file() else path / ('ffmpeg.exe' if os.name == 'nt' else 'ffmpeg')
        if candidate.is_file():
            return str(candidate)
    executable = shutil.which('ffmpeg')
    if not executable:
        raise VoiceAudioError('服务器缺少 FFmpeg，暂不能转换该录音格式；请上传16位 PCM WAV，或联系管理员安装 FFmpeg', 'ffmpeg_missing', 503)
    return executable


def _wave_info(path):
    try:
        with wave.open(str(path), 'rb') as audio:
            frames, channels, width = audio.getnframes(), audio.getnchannels(), audio.getsampwidth()
            if frames * channels * width > MAX_AUDIO_SIZE:
                return None
            if frames:
                audio.setpos(frames - 1)
            if frames and len(audio.readframes(1)) != channels * width:
                return None
            return frames / audio.getframerate(), audio.getframerate(), channels, width
    except (wave.Error, EOFError, OSError, ZeroDivisionError):
        return None


@contextmanager
@sensitive_variables()
def prepared_voice_audio(upload, sample_start=0):
    try:
        start = float(sample_start)
        if not 0 <= start <= MAX_AUDIO_DURATION:
            raise ValueError()
    except (ValueError, TypeError, OverflowError):
        raise VoiceAudioError('克隆片段起点无效，请选择录音中的有效位置', 'invalid_sample_start') from None
    # Private application storage avoids public /media URLs entirely.
    base = Path(getattr(settings, 'BASE_DIR', Path(settings.MEDIA_ROOT).parent)).resolve()
    private_root = (base / 'private' / 'voice-clone').resolve()
    public_roots = [Path(settings.MEDIA_ROOT).resolve(), (base / 'static').resolve()]
    if getattr(settings, 'STATIC_ROOT', None):
        public_roots.append(Path(settings.STATIC_ROOT).resolve())
    if any(private_root == item or private_root.is_relative_to(item) for item in public_roots):
        raise VoiceAudioError('音频临时目录不能位于公开媒体目录内', 'temporary_storage', 503)
    try:
        private_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError:
        raise VoiceAudioError('服务器无法创建私有音频目录，请管理员检查写入权限', 'temporary_storage', 503) from None
    with tempfile.TemporaryDirectory(prefix='aifriends-voice-', dir=private_root) as directory:
        root = Path(directory).resolve()
        if root.parent != private_root:
            raise VoiceAudioError('音频临时目录配置异常', 'temporary_storage', 503)
        source, target = root / 'input.audio', root / 'sample.wav'
        count = 0
        with source.open('wb') as output:
            for chunk in upload.chunks():
                count += len(chunk)
                if count > MAX_AUDIO_SIZE:
                    raise VoiceAudioError('声音文件不能超过100MB', 'audio_too_large')
                output.write(chunk)
        if not count:
            raise VoiceAudioError('声音文件为空，请重新上传', 'empty_audio')
        info = _wave_info(source)
        if not info or not 16000 <= info[1] <= 48000 or info[2] not in (1, 2) or info[3] != 2:
            try:
                process = subprocess.run([
                    _ffmpeg(), '-nostdin', '-y', '-hide_banner', '-loglevel', 'error',
                    '-protocol_whitelist', 'file,pipe', '-format_whitelist', CONTAINERS,
                    '-i', str(source), '-map', '0:a:0', '-vn', '-map_metadata', '-1',
                    '-t', str(MAX_AUDIO_DURATION + 1), '-ac', '1', '-ar', '24000', '-c:a', 'pcm_s16le', str(target),
                ], capture_output=True, timeout=50, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            except subprocess.TimeoutExpired:
                raise VoiceAudioError('音频处理超时，请使用5分钟以内的录音，或先截取所需人声', 'audio_timeout') from None
            except OSError:
                raise VoiceAudioError('服务器无法运行 FFmpeg，请管理员检查安装与执行权限', 'ffmpeg_unavailable', 503) from None
            if process.returncode or not target.is_file():
                raise VoiceAudioError('无法解码音频，文件可能损坏或没有音轨，请重新导出音频', 'audio_decode_failed')
            source = target
            info = _wave_info(source)
        if not info:
            raise VoiceAudioError('未能读取有效的音频数据，请重新录制', 'audio_decode_failed')
        duration = info[0]
        if duration < 10:
            raise VoiceAudioError('录音时长不足10秒，请上传10秒至5分钟的清晰人声', 'audio_too_short')
        if duration > MAX_AUDIO_DURATION + .05:
            raise VoiceAudioError('录音超过5分钟，请截取5分钟以内的音频后再上传', 'audio_too_long')
        if duration - start < 10:
            raise VoiceAudioError('所选片段不足10秒，请将片段起点向前调整', 'sample_too_short')
        # Validate the entire upload above, but submit only a provider-compatible
        # sample. A long upload must never become an overlong enrollment request.
        with wave.open(str(source), 'rb') as original:
            original.setpos(int(start * original.getframerate()))
            frames = original.readframes(int(min(SAMPLE_SECONDS, duration - start) * original.getframerate()))
            buffer = io.BytesIO()
            with wave.open(buffer, 'wb') as output:
                output.setnchannels(original.getnchannels()); output.setsampwidth(original.getsampwidth())
                output.setframerate(original.getframerate()); output.writeframes(frames)
            sample = buffer.getvalue()
        if len(sample) >= 10 * 1024 * 1024:
            raise VoiceAudioError('处理后的音频仍超过10MB，请缩短录音后重试', 'audio_too_large')
        yield WAV_DATA_PREFIX + base64.b64encode(sample).decode('ascii'), duration


@sensitive_variables()
def normalize_realtime_voice_sample(sample):
    """Prepare the clipped PCM WAV for Omni's mono, minimum 24 kHz input."""
    try:
        if not sample.startswith(WAV_DATA_PREFIX):
            raise ValueError
        decoded = base64.b64decode(sample[len(WAV_DATA_PREFIX):], validate=True)
        with wave.open(io.BytesIO(decoded), 'rb') as source:
            rate, channels = source.getframerate(), source.getnchannels()
            frame_count = source.getnframes()
            if (source.getsampwidth() != 2 or channels not in (1, 2)
                    or not 16000 <= rate <= 48000 or not 0 < frame_count <= rate * SAMPLE_SECONDS):
                raise ValueError
            pcm = source.readframes(frame_count)
            if len(pcm) != frame_count * channels * 2:
                raise ValueError
    except (ValueError, EOFError, wave.Error):
        raise VoiceAudioError('无法转换通话音色的参考片段，请重试或更换录音', 'invalid_realtime_sample') from None

    if channels == 1 and rate >= REALTIME_MIN_SAMPLE_RATE:
        return sample

    signal = array('h')
    signal.frombytes(pcm)
    if channels == 2:
        signal = array('h', ((left + right) // 2 for left, right in zip(signal[::2], signal[1::2])))

    output_rate = max(rate, REALTIME_MIN_SAMPLE_RATE)
    if output_rate > rate:
        # Upsample the clipped mono signal using linear interpolation.
        resampled = array('h')
        for index in range(frame_count * output_rate // rate):
            position, fraction = divmod(index * rate, output_rate)
            left = signal[position]
            right = signal[min(position + 1, frame_count - 1)]
            resampled.append((left * (output_rate - fraction) + right * fraction) // output_rate)
        signal = resampled

    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(output_rate)
        output.writeframes(signal.tobytes())
    return WAV_DATA_PREFIX + base64.b64encode(buffer.getvalue()).decode('ascii')
