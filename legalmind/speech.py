"""Speech to text for voice questions. Optional: nothing else depends on it."""

from legalmind.config import Settings
from legalmind.errors import ConfigurationError, FileTooLargeError, RequestError
from legalmind.languages import Language
from legalmind.llm import parse_route
from legalmind.llm.openai_compatible import OpenAICompatibleProvider


def audio_extension(content: bytes) -> str:
    """The provider goes by file extension, so it is taken from the content."""
    if content[:4] == b"RIFF" and content[8:12] == b"WAVE":
        return "wav"
    if content[4:8] == b"ftyp":
        return "m4a"
    starts = {b"OggS": "ogg", b"\x1aE\xdf\xa3": "webm", b"fLaC": "flac", b"ID3": "mp3"}
    for start, extension in starts.items():
        if content.startswith(start):
            return extension
    if len(content) > 1 and content[0] == 0xFF and content[1] & 0xE0 == 0xE0:
        return "mp3"
    raise RequestError("This audio format is not supported. Use WAV, MP3, M4A, OGG, WEBM or FLAC.")


class Speech:
    def __init__(self, settings: Settings):
        self._settings = settings

    @property
    def available(self) -> bool:
        route = self._settings.speech_route
        return bool(route and parse_route(self._settings, route, "SPEECH_ROUTE")[2])

    def transcribe(self, audio: bytes, language: Language = "en") -> str:
        """English is not passed on, so another spoken language is still recognised."""
        limit = self._settings.max_audio_mb
        if len(audio) > limit * 1024 * 1024:
            raise FileTooLargeError(f"This recording is larger than the {limit} MB limit.")
        extension = audio_extension(audio)
        if not self._settings.speech_route:
            raise ConfigurationError("Voice questions are turned off.")
        name, model, key, url = parse_route(
            self._settings, self._settings.speech_route, "SPEECH_ROUTE"
        )
        if not key:
            raise ConfigurationError(f"Voice questions need {name.upper()}_API_KEY.")
        provider = OpenAICompatibleProvider(name, key, url, self._settings.llm_timeout_seconds)
        spoken = None if language == "en" else language
        text = provider.transcribe(model, f"question.{extension}", audio, spoken).strip()
        if not text:
            raise RequestError("No speech was heard. Please try again.")
        return text
