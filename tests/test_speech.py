import pytest
from pydantic import SecretStr

from legalmind.errors import LLMRateLimitError, LLMTemporaryError, RequestError
from legalmind.speech import Speech

WAV = b"RIFF\x00\x00\x00\x00WAVEfmt "


def send(user, content):
    return user.post("/transcriptions", files={"file": ("anything.exe", content)})


def test_speech_becomes_text(alice, ai):
    assert send(alice, WAV).json() == {"text": "What is the rent?"}
    assert b"question.wav" in ai.audio[0] and b"whisper-large-v3-turbo" in ai.audio[0]


@pytest.mark.parametrize("content", [b"", b"MZ\x00", b"hello"])
def test_other_files_are_not_sent(alice, ai, content):
    assert send(alice, content).status_code == 422
    assert ai.audio == []


def test_silence_size_and_outage(alice, ai, services):
    ai.transcript = "  "
    assert "No speech" in send(alice, WAV).json()["error"]["message"]
    ai.error = (503, "down")
    assert send(alice, WAV).status_code == 503
    services.settings.max_audio_mb = 1
    assert send(alice, WAV + b"0" * 1024 * 1024).status_code == 413


@pytest.mark.parametrize("change", [{"speech_route": ""}, {"speech_route": "gemini:x"}])
def test_missing_speech_setup_only_affects_voice(alice, services, change):
    for name, value in change.items():
        setattr(services.settings, name, value)
    assert send(alice, WAV).json()["error"]["code"] == "not_configured"
    assert alice.get("/documents").status_code == 200


def heard(monkeypatch, services, whisper, listen=None):
    """Replace the services with scripted ones, and return which calls were made."""
    from legalmind.llm.openai_compatible import OpenAICompatibleProvider as Provider

    calls = []

    def transcribe(self, model, filename, audio, language=None, hint=""):
        calls.append((model, language))
        return whisper[language]

    def hear(self, model, prompt, audio, extension):
        calls.append((model, prompt))
        if isinstance(listen, Exception):
            raise listen
        return listen

    monkeypatch.setattr(Provider, "transcribe", transcribe)
    monkeypatch.setattr(Provider, "listen", hear)
    services.settings.gemini_api_key = SecretStr("x")
    services.settings.speech_first_routes = "gemini:flash" if listen else ""
    return calls


def test_english_spoken_with_hindi_selected(services, monkeypatch):
    calls = heard(
        monkeypatch, services, {None: ("Who pays?", "english"), "hi": ("वाल इस", "hindi")}
    )
    assert services.speech.transcribe(WAV, "hi") == "Who pays?"
    assert len(calls) == 1


def test_hindi_heard_as_urdu_is_asked_again(services, monkeypatch):
    calls = heard(monkeypatch, services, {None: ("کون", "urdu"), "hi": ("कौन देगा?", "hindi")})
    assert services.speech.transcribe(WAV, "en") == "कौन देगा?"
    assert [language for _, language in calls] == [None, "hi"]


def test_better_listener_first_and_the_other_when_it_fails(services, monkeypatch):
    whisper = {None: ("From Whisper", "english")}
    heard(monkeypatch, services, whisper, "मारी डिपोजिट क्यारे मळशे?")
    assert services.speech.transcribe(WAV, "gu") == "મારી ડિપોજિટ ક્યારે મળશે?"
    assert services.speech.transcribe(WAV, "hi") == "मारी डिपोजिट क्यारे मळशे?"
    calls = heard(monkeypatch, services, whisper, LLMRateLimitError("limit"))
    assert services.speech.transcribe(WAV, "en") == "From Whisper"
    assert len(calls) == 2
    heard(monkeypatch, services, whisper, "NONE")
    with pytest.raises(RequestError):
        services.speech.transcribe(WAV, "en")


def test_reading_aloud(alice, client, services, monkeypatch):
    services.settings.gemini_api_key = SecretStr("x")
    services.settings.voice_routes = "gemini:busy,gemini:free"
    asked = []

    def gemini(self, model, key, url, text):
        asked.append((model, text))
        if model == "busy":
            raise LLMTemporaryError("limit")
        yield b"\x01\x00"
        yield b"\x02\x00"

    monkeypatch.setattr(Speech, "_gemini", gemini)
    reply = alice.post("/speech", json={"text": "नमस्ते"})
    assert reply.content == b"\x01\x00\x02\x00"
    assert asked == [("busy", "नमस्ते"), ("free", "नमस्ते")]
    assert client.post("/api/v1/speech", json={"text": "x"}).status_code == 401

    services.settings.voice_routes = ""
    monkeypatch.setattr(Speech, "_espeak", lambda *_: b"\x03\x00")
    assert alice.post("/speech", json={"text": "hello"}).content == b"\x03\x00"
    monkeypatch.setattr(Speech, "_espeak", lambda *_: b"")
    assert alice.post("/speech", json={"text": "hello"}).status_code == 503
