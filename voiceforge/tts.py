from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any


LOCAL_TTS_CATALOG: list[dict[str, str]] = [
    {
        "id": "windows-sapi",
        "name": "Windows Built-in Speech (SAPI)",
        "languages": "Installed OS Voices (EN/TR)",
        "license": "OS Built-in (Free, Offline)",
        "status": "available" if os.name == "nt" else "unavailable",
        "note": "Uses local System.Speech voices installed on Windows with zero internet usage.",
    },
    {
        "id": "piper-tr-fahrettin",
        "name": "Piper VITS (tr_TR-fahrettin-medium)",
        "languages": "Turkish (tr-TR)",
        "license": "MIT",
        "status": "available" if shutil.which("piper") else "not_installed",
        "note": "Optional external open-source ONNX CLI. Install piper locally to enable.",
    },
    {
        "id": "piper-en-lessac",
        "name": "Piper VITS (en_US-lessac-medium)",
        "languages": "English (en-US)",
        "license": "MIT",
        "status": "available" if shutil.which("piper") else "not_installed",
        "note": "Optional external open-source ONNX CLI. Install piper locally to enable.",
    },
]


def list_windows_sapi_voices() -> list[dict[str, str]]:
    """Discover locally installed Windows SAPI speech voices without external APIs."""
    if os.name != "nt":
        return []
    ps = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$v = $s.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object { "
        "[PSCustomObject]@{ name = $_.VoiceInfo.Name; culture = $_.VoiceInfo.Culture.Name; gender = $_.VoiceInfo.Gender.ToString() } }; "
        "$v | ConvertTo-Json -Compress"
    )
    try:
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
            capture_output=True,
            text=True,
            timeout=6,
            check=False,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return []
        parsed = json.loads(res.stdout.strip())
        if isinstance(parsed, dict):
            return [parsed]
        return parsed if isinstance(parsed, list) else []
    except Exception:
        return []


def synthesize_windows_sapi_wav(text: str, voice_name: str | None = None, rate: int = 0) -> bytes:
    """
    Synthesize text to PCM WAV bytes locally via Windows System.Speech (SAPI).
    Text is passed via environment variable to eliminate any shell/script injection.
    """
    if os.name != "nt":
        raise RuntimeError("Windows SAPI synthesis is only available on Windows hosts.")
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("Text for synthesis cannot be empty.")
    if len(cleaned) > 5000:
        raise ValueError("Text exceeds 5000 character single-synthesis limit.")

    rate_clamped = max(-10, min(10, int(rate)))
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        wav_path = Path(tf.name)

    ps = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.Rate = [int]$env:VF_TTS_RATE; "
        "if ($env:VF_TTS_VOICE) { $s.SelectVoice($env:VF_TTS_VOICE) }; "
        "$s.SetOutputToWaveFile($env:VF_TTS_OUT); "
        "$s.Speak($env:VF_TTS_TEXT); "
        "$s.Dispose()"
    )
    env = os.environ.copy()
    env["VF_TTS_TEXT"] = cleaned
    env["VF_TTS_OUT"] = str(wav_path)
    env["VF_TTS_RATE"] = str(rate_clamped)
    env["VF_TTS_VOICE"] = voice_name or ""

    try:
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
            capture_output=True,
            text=True,
            env=env,
            timeout=15,
            check=False,
        )
        if res.returncode != 0 or not wav_path.exists() or wav_path.stat().st_size < 44:
            err = res.stderr.strip() or "Windows SAPI failed to synthesize audio."
            raise RuntimeError(err)
        return wav_path.read_bytes()
    finally:
        if wav_path.exists():
            wav_path.unlink(missing_ok=True)


def get_tts_status() -> dict[str, Any]:
    return {
        "engines": LOCAL_TTS_CATALOG,
        "sapi_voices": list_windows_sapi_voices(),
    }
