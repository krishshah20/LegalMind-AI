import pytest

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
