"""Compatibility import; enrollment transport lives in the service layer."""
from web.services.voice_enrollment import VoiceServiceError, create_voice

__all__ = ['VoiceServiceError', 'create_voice']
