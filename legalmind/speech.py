"""Hears voice questions and reads answers aloud. Optional: nothing else depends on it."""

import base64
import json
import logging
import shutil
import subprocess
import unicodedata
from collections.abc import Iterator

import httpx
import numpy as np

from legalmind.config import Settings
from legalmind.errors import (
    ConfigurationError,
    FileTooLargeError,
    LLMError,
    LLMTemporaryError,
    RequestError,
)
from legalmind.languages import NAMES, Language, language_of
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


logger = logging.getLogger(__name__)

LISTEN_SECONDS = 20  # then the next service is tried, because someone is waiting
SAMPLE_RATE = 24_000  # spoken answers are 16-bit mono at this rate
LISTEN = (
    "Write down exactly what the person says in this recording. It is a question about Indian law "
    "or a legal document, in English, Hindi or Gujarati, most likely {language}. Write English in "
    "English letters, Hindi in Devanagari and Gujarati in Gujarati letters. If a word is unclear, "
    "choose the word that makes sense in the sentence. Do not answer or translate it. Reply with "
    "the words only, or with NONE if nobody speaks."
)
# Words that are often misheard. Whisper takes them as the text that came before.
HINTS: dict[Language, str] = {
    "en": "A question about Indian law: India, landlord, tenant, security deposit, rent agreement, "
    "notice period, FIR, bail, cheque bounce.",
    "hi": "भारत के कानून के बारे में सवाल: मकान मालिक, किरायेदार, जमा राशि, नोटिस, एफआईआर, ज़मानत, "
    "चेक बाउंस।",
    "gu": "ભારતના કાયદા વિશે સવાલ: મકાનમાલિક, ભાડૂત, ડિપોઝિટ, નોટિસ, એફઆઈઆર, જામીન, ચેક બાઉન્સ.",
}


def in_gujarati_letters(text: str) -> str:
    """Gujarati is sometimes written down in Hindi letters. The two alphabets line up."""
    return "".join(
        chr(ord(c) + 0x180) if "\u0900" <= c <= "\u0963" or "\u0966" <= c <= "\u096f" else c
        for c in unicodedata.normalize("NFD", text)
    )


class Speech:
    def __init__(self, settings: Settings):
        self._settings = settings

    def _routes(self, routes: str, setting: str) -> list[tuple[str, str, str, str]]:
        entries = dict.fromkeys(part.strip() for part in routes.split(",") if part.strip())
        parsed = [parse_route(self._settings, entry, setting) for entry in entries]
        return [route for route in parsed if route[2]]

    @property
    def _listeners(self) -> list[tuple[str, str, str, str]]:
        settings = self._settings
        if not settings.speech_route:
            return []
        return self._routes(
            f"{settings.speech_first_routes},{settings.speech_route}", "SPEECH_ROUTE"
        )

    @property
    def available(self) -> bool:
        return bool(self._listeners)

    # Hearing

    def transcribe(self, audio: bytes, language: Language = "en") -> str:
        """`language` is the likely one. People also ask in English with Hindi selected."""
        limit = self._settings.max_audio_mb
        if len(audio) > limit * 1024 * 1024:
            raise FileTooLargeError(f"This recording is larger than the {limit} MB limit.")
        extension = audio_extension(audio)
        if not self._settings.speech_route:
            raise ConfigurationError("Voice questions are turned off.")
        if not self._listeners:
            raise ConfigurationError("Voice questions need GEMINI_API_KEY or GROQ_API_KEY.")
        last: LLMError | None = None
        for name, model, key, url in self._listeners:
            provider = OpenAICompatibleProvider(name, key, url, LISTEN_SECONDS)
            try:
                if "whisper" in model:
                    text = self._whisper(provider, model, f"question.{extension}", audio, language)
                else:
                    prompt = LISTEN.format(language=NAMES[language])
                    text = provider.listen(model, prompt, audio, extension)
            except LLMError as error:
                logger.warning("Listening failed", extra={"model": model, "error": str(error)})
                last = error
                continue
            text = text.strip()
            if not text or text.strip(".").upper() == "NONE":
                raise RequestError("No speech was heard. Please try again.")
            if language == "gu" and language_of(text, "gu") == "hi":
                text = in_gujarati_letters(text)
            return text
        raise last or LLMTemporaryError("Voice questions are not available right now.")

    def _whisper(
        self,
        provider: OpenAICompatibleProvider,
        model: str,
        filename: str,
        audio: bytes,
        language: Language,
    ) -> str:
        """Told the wrong language, Whisper writes nonsense. So it says first what it hears."""
        text, heard = provider.transcribe(model, filename, audio)
        if heard in ("", "english", "en"):
            return text
        if language == "en":
            if heard in ("hindi", "gujarati", "hi", "gu"):
                return text
            language = "hi" if heard in ("urdu", "ur") else "en"
        return provider.transcribe(model, filename, audio, language, HINTS[language])[0]

    # Reading aloud

    def speak(self, text: str, language: Language) -> Iterator[bytes]:
        """Sound in pieces, so it can start playing at once. Fails before the first piece or not
        at all, unless the voice service stops halfway."""
        text = text[: self._settings.max_spoken_chars]
        for name, model, key, url in self._routes(self._settings.voice_routes, "VOICE_ROUTES"):
            if name != "gemini":
                raise ConfigurationError("VOICE_ROUTES can only use gemini.")
            pieces = self._gemini(model, key, url, text)
            try:
                first = next(pieces)
            except (LLMError, StopIteration) as error:
                logger.warning("Voice failed", extra={"model": model, "error": str(error)})
                continue
            return _joined(first, pieces)
        sound = self._espeak(text, language)
        if not sound:
            raise LLMTemporaryError(
                "No voice is available right now. Please try again in a minute."
            )
        return iter([sound])

    def _gemini(self, model: str, key: str, url: str, text: str) -> Iterator[bytes]:
        base = url.rstrip("/").removesuffix("/openai")
        voice = {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": self._settings.voice_name}}}
        body = {
            "contents": [{"parts": [{"text": text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": voice},
        }
        try:
            with httpx.stream(
                "POST",
                f"{base}/models/{model}:streamGenerateContent?alt=sse",
                headers={"x-goog-api-key": key},
                json=body,
                timeout=httpx.Timeout(20, connect=10),
            ) as response:
                if response.status_code != 200:
                    raise LLMTemporaryError(f"The voice service replied {response.status_code}.")
                for line in response.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    for candidate in json.loads(line[5:]).get("candidates") or []:
                        for part in (candidate.get("content") or {}).get("parts") or []:
                            if data := (part.get("inlineData") or {}).get("data"):
                                yield base64.b64decode(data)
        except (httpx.HTTPError, ValueError) as error:
            raise LLMTemporaryError("The voice service could not be reached.") from error

    def _espeak(self, text: str, language: Language) -> bytes:
        """A robotic voice that needs no internet and has no limit. Its Gujarati is too unclear."""
        program = shutil.which("espeak-ng")
        if not program or language == "gu":
            return b""
        try:
            wav = subprocess.run(  # noqa: S603 - a fixed command, the text goes in as input
                [program, "-v", language, "-s", "145", "--stdin", "--stdout"],
                input=text.encode(),
                capture_output=True,
                timeout=30,
                check=True,
            ).stdout
        except (OSError, subprocess.SubprocessError) as error:
            logger.warning("Voice failed", extra={"model": "espeak-ng", "error": str(error)})
            return b""
        rate = int.from_bytes(wav[24:28], "little")
        samples = np.frombuffer(wav[44 : len(wav) - len(wav) % 2], "<i2")
        if not rate or not samples.size:
            return b""
        at = np.arange(int(samples.size * SAMPLE_RATE / rate)) * rate / SAMPLE_RATE
        return np.interp(at, np.arange(samples.size), samples).astype("<i2").tobytes()


def _joined(first: bytes, rest: Iterator[bytes]) -> Iterator[bytes]:
    yield first
    yield from rest
