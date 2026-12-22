"""Speech from voices on this computer: Windows voices, and Piper if the user installed it."""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time
from typing import Any, Callable, Iterable

import numpy as np

from .codecs import NO_WINDOW, find_tool, read_wav_bytes
from .dsp import AudioBuffer, AudioError, convert_channels, resample_audio, silence
from .script import Pause, Speech

PIECE_TIMEOUT = 180  # Seconds without any progress
MAX_MODEL_BYTES = 400 * 1024 * 1024
_MODEL_NAME = re.compile(r"[\w][\w.\-]{0,99}\.onnx(\.json)?", re.ASCII)

# Windows has two sets of voices. The newer one (OneCore) also contains the voices that are added in the
# Windows settings, for example Turkish; the older one contains voices of other vendors.
_LIST_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
$voices = @()
try {
  $type = [Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Media.SpeechSynthesis, ContentType = WindowsRuntime]
  foreach ($v in $type::AllVoices) {
    $voices += [PSCustomObject]@{ set = 'onecore'; name = $v.DisplayName; language = $v.Language; gender = "$($v.Gender)" }
  }
} catch { }
try {
  Add-Type -AssemblyName System.Speech
  $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
  foreach ($v in $s.GetInstalledVoices()) {
    if ($v.Enabled) {
      $i = $v.VoiceInfo
      $voices += [PSCustomObject]@{ set = 'sapi'; name = $i.Name; language = $i.Culture.Name; gender = "$($i.Gender)" }
    }
  }
} catch { }
ConvertTo-Json -Compress -InputObject @($voices)
"""

# Reads its work from a JSON file, so no text ever becomes part of a command.
_SPEAK_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$jobs = Get-Content -LiteralPath $env:VOICEFORGE_JOBS -Raw -Encoding UTF8 | ConvertFrom-Json
$one = $null; $old = $null
foreach ($job in $jobs) {
  if ($job.set -eq 'onecore') {
    if (-not $one) {
      Add-Type -AssemblyName System.Runtime.WindowsRuntime
      $type = [Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Media.SpeechSynthesis, ContentType = WindowsRuntime]
      $result = [Windows.Media.SpeechSynthesis.SpeechSynthesisStream, Windows.Media.SpeechSynthesis, ContentType = WindowsRuntime]
      $asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
      $one = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
    }
    $one.Voice = $type::AllVoices | Where-Object { $_.DisplayName -eq $job.name -and $_.Language -eq $job.language } | Select-Object -First 1
    $one.Options.SpeakingRate = [double]$job.rate
    $one.Options.AudioPitch = [double]$job.pitch
    $task = $asTask.MakeGenericMethod($result).Invoke($null, @($one.SynthesizeTextToStreamAsync($job.text)))
    $stream = $task.GetAwaiter().GetResult()
    $reader = [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($stream)
    $file = [System.IO.File]::Create($job.out)
    $reader.CopyTo($file)
    $file.Dispose(); $reader.Dispose()
  } else {
    if (-not $old) {
      Add-Type -AssemblyName System.Speech
      $old = New-Object System.Speech.Synthesis.SpeechSynthesizer
    }
    $old.SelectVoice($job.name)
    $old.SetOutputToWaveFile($job.out)
    $old.SpeakSsml($job.ssml)
    $old.SetOutputToNull()
  }
  [Console]::Out.WriteLine('done')
}
"""


@dataclass(frozen=True)
class VoiceSettings:
    voice: str
    rate: float = 1.0  # 1 is the normal speed of the voice
    pitch: int = 0  # Percent; Piper voices have no pitch control


def default_data_dir() -> Path:
    if os.environ.get("VOICEFORGE_DATA_DIR"):
        return Path(os.environ["VOICEFORGE_DATA_DIR"])
    if os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "VoiceForge"
    return Path.home() / ".local" / "share" / "voiceforge"


# --- Piper models ---------------------------------------------------------------------------------


class ModelFolder:
    """Voice models the user added: `name.onnx` together with `name.onnx.json`."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder.resolve()  # Piper is started in another folder

    def list(self) -> list[dict[str, Any]]:
        models = []
        for path in sorted(self.folder.glob("*.onnx")) if self.folder.is_dir() else []:
            entry = {"name": path.stem, "size": path.stat().st_size, "ready": False, "language": "", "sample_rate": 0}
            try:
                config = json.loads(Path(f"{path}.json").read_text("utf-8"))
                entry["sample_rate"] = int(config["audio"]["sample_rate"])
                entry["language"] = str(config.get("language", {}).get("code") or config["espeak"]["voice"]).replace("_", "-")
                entry["ready"] = True
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass  # Shown as incomplete
            models.append(entry)
        return models

    def path(self, name: str) -> Path:
        """Raises KeyError unless this model is complete. Only listed names are ever used as a path."""
        if any(m["name"] == name and m["ready"] for m in self.list()):
            return self.folder / f"{name}.onnx"
        raise KeyError(name)

    def add(self, name: str, read: Callable[[int], bytes], length: int) -> None:
        if not _MODEL_NAME.fullmatch(name):
            raise AudioError("bad_model", "Choose the .onnx file of a voice and its .onnx.json file.")
        self.folder.mkdir(parents=True, exist_ok=True)
        handle, partial = tempfile.mkstemp(dir=self.folder, suffix=".part")
        try:
            with os.fdopen(handle, "wb") as file:
                while length > 0:
                    chunk = read(min(length, 1024 * 1024))
                    if not chunk:
                        raise ConnectionError("The upload ended early.")
                    file.write(chunk)
                    length -= len(chunk)
            if name.endswith(".json"):
                try:
                    int(json.loads(Path(partial).read_text("utf-8"))["audio"]["sample_rate"])
                except (ValueError, KeyError, TypeError) as exc:
                    raise AudioError("bad_model", "This is not the description file of a Piper voice.") from exc
            os.replace(partial, self.folder / name)
        finally:
            Path(partial).unlink(missing_ok=True)

    def delete(self, name: str) -> None:
        if not any(m["name"] == name for m in self.list()):
            raise KeyError(name)
        (self.folder / f"{name}.onnx").unlink()
        (self.folder / f"{name}.onnx.json").unlink(missing_ok=True)


# --- Voices ---------------------------------------------------------------------------------------


def _powershell(script: str) -> list[str]:
    root = os.environ.get("SystemRoot", r"C:\Windows")
    program = Path(root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    return [str(program), "-NoProfile", "-NonInteractive", "-Command", script]


def list_windows_voices() -> list[dict[str, Any]]:
    if os.name != "nt":
        return []
    try:
        done = subprocess.run(_powershell(_LIST_SCRIPT), capture_output=True, timeout=30, creationflags=NO_WINDOW)
        found = json.loads(done.stdout.decode("utf-8"))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []
    newer = {(v["name"], v["language"]) for v in found if v["set"] == "onecore"}
    # "Microsoft Zira Desktop" is the older copy of "Microsoft Zira"
    kept = [
        v for v in found if v["set"] == "onecore" or (v["name"].removesuffix(" Desktop"), v["language"]) not in newer
    ]
    return [
        {
            "id": f"{v['set']}:{v['name']}|{v['language']}",
            "name": v["name"],
            "language": v["language"],
            "gender": v["gender"].lower(),
            "engine": "windows",
            "pitch": True,
        }
        for v in kept
    ]


class VoiceCatalog:
    def __init__(self, models: ModelFolder) -> None:
        self.models = models
        self._windows: list[dict[str, Any]] | None = None
        self._lock = threading.Lock()

    def list(self, refresh: bool = False) -> list[dict[str, Any]]:
        with self._lock:  # Asking Windows takes about a second, so the answer is kept
            if self._windows is None or refresh:
                self._windows = list_windows_voices()
            voices = list(self._windows)
        if find_tool("piper"):
            voices += [
                {
                    "id": f"piper:{m['name']}",
                    "name": m["name"],
                    "language": m["language"],
                    "gender": "",
                    "engine": "piper",
                    "pitch": False,
                }
                for m in self.models.list()
                if m["ready"]
            ]
        return voices

    def has(self, voice_id: str) -> bool:
        return any(v["id"] == voice_id for v in self.list())


# --- Speaking -------------------------------------------------------------------------------------


class Cancelled(Exception):
    pass


def _ssml(text: str, settings: VoiceSettings, language: str) -> str:
    clean = "".join(c for c in text if c >= " ")
    for char, entity in (("&", "&amp;"), ("<", "&lt;"), (">", "&gt;")):
        clean = clean.replace(char, entity)
    language = re.sub(r"[^A-Za-z0-9\-]", "", language) or "en-US"
    return (
        f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="{language}">'
        f'<prosody pitch="{settings.pitch:+d}%" rate="{round((settings.rate - 1) * 100):+d}%">{clean}</prosody></speak>'
    )


def _watch(process: subprocess.Popen, files: list[Path], should_stop: Callable[[], bool], on_file: Callable[[], None]) -> None:
    """Wait for the program, report every finished file and stop it when asked or when it hangs."""
    finished, last_change = 0, time.monotonic()
    try:
        while process.poll() is None:
            if should_stop():
                raise Cancelled
            # A file is complete as soon as the next one exists
            ready = max(0, sum(f.exists() for f in files) - 1)
            if ready > finished:
                for _ in range(ready - finished):
                    on_file()
                finished, last_change = ready, time.monotonic()
            if time.monotonic() - last_change > PIECE_TIMEOUT:
                raise AudioError("tts_failed", "The voice did not answer in time.")
            time.sleep(0.05)
    finally:
        if process.poll() is None:
            process.kill()
        process.wait()
    if process.returncode == 0:
        for _ in range(len(files) - finished):
            on_file()


def _speak_windows(items: list[tuple[str, VoiceSettings, Path]], folder: Path, should_stop: Any, on_file: Any) -> None:
    jobs = []
    for text, settings, out in items:
        kind, _, rest = settings.voice.partition(":")
        name, _, language = rest.rpartition("|")
        job = {"set": kind, "name": name, "language": language, "text": text, "out": str(out)}
        job |= {"rate": settings.rate, "pitch": 1.0 + settings.pitch / 100.0, "ssml": _ssml(text, settings, language)}
        jobs.append(job)
    work = folder / "jobs.json"
    work.write_text(json.dumps(jobs), "utf-8")
    with (folder / "errors.txt").open("wb") as errors:
        process = subprocess.Popen(
            _powershell(_SPEAK_SCRIPT),
            env={**os.environ, "VOICEFORGE_JOBS": str(work)},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=errors,
            creationflags=NO_WINDOW,
        )
        _watch(process, [out for _, _, out in items], should_stop, on_file)
    if process.returncode != 0:
        raise AudioError("tts_failed", "Windows could not speak the text with this voice.")


def _speak_piper(
    text: str, settings: VoiceSettings, out: Path, models: ModelFolder, gpu: bool, should_stop: Any, on_file: Any
) -> None:
    piper = find_tool("piper")
    if piper is None:
        raise AudioError("piper_missing", "Piper is not installed.")
    try:
        model = models.path(settings.voice.removeprefix("piper:"))
    except KeyError as exc:
        raise AudioError("voice_missing", "This voice is not installed.") from exc
    command = [piper, "--model", str(model), "--output_file", str(out), "--length_scale", f"{1.0 / settings.rate:.3f}"]
    source = out.with_suffix(".txt")
    source.write_text(re.sub(r"\s+", " ", text) + "\n", "utf-8")
    with source.open("rb") as stdin:
        process = subprocess.Popen(
            [*command, "--cuda"] if gpu else command,
            env={**os.environ, "PYTHONUTF8": "1"},  # The text is UTF-8, whatever the Windows language is
            cwd=out.parent,
            stdin=stdin,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
        )
        _watch(process, [out], should_stop, on_file)
    if process.returncode != 0:
        raise AudioError("tts_failed", "Piper could not speak the text with this voice.")


def speak(
    parts: Iterable[Speech | Pause],
    voices: dict[str, VoiceSettings],
    catalog: VoiceCatalog,
    *,
    paragraph_pause_ms: int = 500,
    gpu: bool = False,
    should_stop: Callable[[], bool] = lambda: False,
    on_piece: Callable[[], None] = lambda: None,
) -> AudioBuffer:
    """Speak a parsed script. `voices` maps speakers to voices; the empty name is used for all others."""
    parts = list(parts)
    spoken = [p for p in parts if isinstance(p, Speech)]
    chosen = [voices.get(p.speaker, voices[""]) for p in spoken]
    for settings in set(chosen):
        if not catalog.has(settings.voice):
            raise AudioError("voice_missing", "This voice is not installed.")
    with tempfile.TemporaryDirectory(prefix="voiceforge-", ignore_cleanup_errors=True) as name:
        folder = Path(name)
        outputs = [folder / f"{i:05d}.wav" for i in range(len(spoken))]
        work = list(zip((p.text for p in spoken), chosen, outputs))
        windows = [item for item in work if not item[1].voice.startswith("piper:")]
        if windows:
            _speak_windows(windows, folder, should_stop, on_piece)
        for text, settings, out in work:
            if settings.voice.startswith("piper:"):
                _speak_piper(text, settings, out, catalog.models, gpu, should_stop, on_piece)
        clips = [convert_channels(read_wav_bytes(out.read_bytes()), 1) for out in outputs]

    rate = max(clip.sample_rate for clip in clips)
    ready = iter(clips)
    joined, paragraph = [], None
    for part in parts:
        if paragraph is not None and part.paragraph != paragraph:
            joined.append(silence(paragraph_pause_ms, rate))
        paragraph = part.paragraph
        joined.append(silence(part.ms, rate) if isinstance(part, Pause) else resample_audio(next(ready), rate))
    return AudioBuffer(np.concatenate([clip.samples for clip in joined]), rate)
