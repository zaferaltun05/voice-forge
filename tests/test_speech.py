import json
import os
from pathlib import Path
import sys
import threading

import pytest

from voiceforge.dsp import AudioError, compute_waveform_peaks
from voiceforge.script import MAX_PIECE_CHARS, Pause, Speech, parse_script, split_paragraphs
from voiceforge.tts import Cancelled, ModelFolder, VoiceCatalog, VoiceSettings, speak


def test_paragraphs_speakers_and_pauses():
    text = "Giriş cümlesi.\r\ndevam\r\n\r\n[Ayşe] Merhaba! [pause 800] Nasılsın?\n[Ali] İyiyim.\nSen?\n\n[Duraklama 300] Son."
    assert parse_script(text) == [
        Speech("", "Giriş cümlesi. devam", 0),
        Speech("Ayşe", "Merhaba!", 1),
        Pause(800, 1),
        Speech("Ayşe", "Nasılsın?", 1),
        Speech("Ali", "İyiyim. Sen?", 1),
        Pause(300, 2),
        Speech("Ali", "Son.", 2),
    ]
    assert len(split_paragraphs(parse_script(text))) == 3


def test_long_paragraphs_are_split_between_sentences():
    text = "Bu bir cümledir. " * 400
    parts = parse_script(text)
    assert all(len(p.text) <= MAX_PIECE_CHARS and p.text.endswith(".") for p in parts)
    assert " ".join(p.text for p in parts) == text.strip()
    assert "".join(p.text for p in parse_script("a" * 5000)) == "a" * 5000


@pytest.mark.parametrize("text", ["", "  \n\n ", "[pause 500]", "[Ali]\n\n...", "—"])
def test_scripts_without_words(text):
    with pytest.raises(AudioError) as err:
        parse_script(text)
    assert err.value.code == "script_empty"


def test_speak_with_two_voices_and_pauses(windows_voices, tmp_path):
    catalog = VoiceCatalog(ModelFolder(tmp_path))
    first, last = windows_voices[0]["id"], windows_voices[-1]["id"]
    voices = {"": VoiceSettings(first), "Ali": VoiceSettings(last)}
    pieces = []
    script = "Hello & <b>welcome</b> 'to' \"$env:TEMP\" $(1). \n\n[Ali] One two three."
    audio = speak(parse_script(script), voices, catalog, paragraph_pause_ms=1500, on_piece=lambda: pieces.append(1))
    assert len(pieces) == 2
    peaks = compute_waveform_peaks(audio, int(audio.duration_sec * 10))
    longest = max(len(run) for run in "".join("x" if p > 0.01 else " " for p in peaks).split("x"))
    assert longest >= 14  # The pause between the paragraphs
    fast = speak(parse_script(script), {"": VoiceSettings(first, 2.0), "Ali": VoiceSettings(last, 2.0)}, catalog, paragraph_pause_ms=1500)
    assert fast.duration_sec < audio.duration_sec - 0.5


def test_pitch_changes_the_voice(windows_voices, tmp_path):
    import numpy as np

    catalog = VoiceCatalog(ModelFolder(tmp_path))

    def centre(pitch):
        audio = speak(parse_script("one two three four five"), {"": VoiceSettings(windows_voices[0]["id"], 1.0, pitch)}, catalog)
        sound = audio.samples[:, 0]
        frames = np.lib.stride_tricks.sliding_window_view(sound, 1024)[::512]
        voiced = frames[np.sqrt(np.mean(frames**2, axis=1)) > 0.05]
        lags = range(int(audio.sample_rate / 350), int(audio.sample_rate / 60))
        found = [audio.sample_rate / max(lags, key=lambda lag: float(np.dot(f[lag:], f[:-lag])) / (1024 - lag)) for f in voiced]
        return np.median(found)

    assert centre(40) > 1.1 * centre(-40)


def test_unknown_voice_and_cancel(windows_voices, tmp_path):
    catalog = VoiceCatalog(ModelFolder(tmp_path))
    with pytest.raises(AudioError) as err:
        speak(parse_script("Hello"), {"": VoiceSettings("onecore:Nobody|en-US")}, catalog)
    assert err.value.code == "voice_missing"
    stop = threading.Event()
    stop.set()
    with pytest.raises(Cancelled):
        speak(parse_script("Hello"), {"": VoiceSettings(windows_voices[0]["id"])}, catalog, should_stop=stop.is_set)


# --- Piper: these tests use a small stand-in program, so they check how it is called, not how it sounds ----

FAKE_PIPER = """
import sys, wave
args = dict(zip(sys.argv[1::2], sys.argv[2::2]))
text = sys.stdin.read()
assert "ş" in text and text.count("\\n") == 1, text
seconds = float(args["--length_scale"])
with wave.open(args["--output_file"], "wb") as out:
    out.setnchannels(1); out.setsampwidth(2); out.setframerate(22050)
    out.writeframes(b"\\x00\\x10" * int(22050 * seconds))
"""


def add_model(folder: Path, name="tr_TR-test-medium"):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.onnx").write_bytes(b"model")
    (folder / f"{name}.onnx.json").write_text(json.dumps({"audio": {"sample_rate": 22050}, "espeak": {"voice": "tr"}}))


@pytest.fixture
def fake_piper(tmp_path, monkeypatch):
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "fake.py").write_text(FAKE_PIPER, "utf-8")
    if os.name == "nt":
        (tools / "piper.cmd").write_text(f'@"{sys.executable}" "{tools / "fake.py"}" %*\n')
    else:
        (tools / "piper").write_text(f'#!/bin/sh\nexec "{sys.executable}" "{tools / "fake.py"}" "$@"\n')
        (tools / "piper").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")


def test_piper_voice(fake_piper, tmp_path):
    add_model(tmp_path / "models")
    catalog = VoiceCatalog(ModelFolder(tmp_path / "models"))
    assert catalog.has("piper:tr_TR-test-medium")
    audio = speak(parse_script("Çok\nhoş."), {"": VoiceSettings("piper:tr_TR-test-medium", 2.0)}, catalog)
    assert audio.duration_sec == pytest.approx(0.5, abs=0.01)


def test_model_folder(tmp_path):
    import io

    folder = ModelFolder(tmp_path / "models")
    assert folder.list() == []
    config = json.dumps({"audio": {"sample_rate": 22050}, "language": {"code": "tr_TR"}}).encode()
    folder.add("my-voice.onnx", io.BytesIO(b"model").read, 5)
    assert [m["ready"] for m in folder.list()] == [False]
    folder.add("my-voice.onnx.json", io.BytesIO(config).read, len(config))
    assert folder.list()[0]["ready"] and folder.list()[0]["language"] == "tr-TR"
    for name, body in (("../x.onnx", b"1"), ("a/b.onnx", b"1"), ("x.exe", b"1"), ("x.onnx.json", b"{}"), ("x.onnx.json", b"\xff")):
        with pytest.raises(AudioError):
            folder.add(name, io.BytesIO(body).read, len(body))
    with pytest.raises(ConnectionError):
        folder.add("half.onnx", io.BytesIO(b"12").read, 5)
    assert sorted(p.name for p in folder.folder.iterdir()) == ["my-voice.onnx", "my-voice.onnx.json"]
    with pytest.raises(KeyError):
        folder.delete("../my-voice")
    folder.delete("my-voice")
    assert folder.list() == []
