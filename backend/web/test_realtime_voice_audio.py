import base64
import io
import struct
import wave

from django.test import SimpleTestCase

from web.services.voice_audio import VoiceAudioError, normalize_realtime_voice_sample


def make_sample(rate, channels, pcm):
    wav = io.BytesIO()
    with wave.open(wav, 'wb') as audio:
        audio.setnchannels(channels)
        audio.setsampwidth(2)
        audio.setframerate(rate)
        audio.writeframes(pcm)
    return 'data:audio/wav;base64,' + base64.b64encode(wav.getvalue()).decode('ascii')


class RealtimeVoiceSampleTests(SimpleTestCase):
    def test_mono_low_rate_is_upsampled_without_changing_duration(self):
        original = make_sample(16000, 1, struct.pack('=hh', -300, 300) * 8000)
        with self.open_sample(normalize_realtime_voice_sample(original)) as result:
            self.assertEqual((result.getnchannels(), result.getsampwidth(), result.getframerate()), (1, 2, 24000))
            self.assertEqual(result.getnframes(), 24000)
            self.assertEqual(struct.unpack('=hhh', result.readframes(3)), (-300, 100, 100))

    def test_stereo_is_downmixed_and_compatible_mono_is_reused(self):
        original = make_sample(48000, 2, struct.pack('=hh', 1000, -400) * 48000)
        normalized = normalize_realtime_voice_sample(original)
        with self.open_sample(normalized) as result:
            self.assertEqual((result.getnchannels(), result.getframerate(), result.getnframes()), (1, 48000, 48000))
            self.assertEqual(struct.unpack('=h', result.readframes(1)), (300,))
        self.assertIs(normalize_realtime_voice_sample(normalized), normalized)

    def test_invalid_wav_is_rejected(self):
        with self.assertRaises(VoiceAudioError):
            normalize_realtime_voice_sample('data:audio/wav;base64,AAAA')

    @staticmethod
    def open_sample(data_url):
        return wave.open(io.BytesIO(base64.b64decode(data_url.split(',', 1)[1])), 'rb')
