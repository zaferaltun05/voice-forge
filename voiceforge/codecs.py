"""Reading and writing audio files. WAV is built in; everything else goes through an installed FFmpeg."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

import numpy as np

from .dsp import MAX_RATE, MIN_RATE, AudioBuffer, AudioError, resample_audio

MAX_FRAMES = 4 * 3600 * 48000  # Four hours at 48 kHz
MP3_RATES = (8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000)
FFMPEG_TIMEOUT = 600
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_PCM, _FLOAT, _EXTENSIBLE = 1, 3, 0xFFFE


def _bad(message: str) -> AudioError:
    return AudioError("bad_audio", message)


def read_wav_bytes(raw: bytes) -> AudioBuffer:
    """Decode 8/16/24/32-bit PCM and 32/64-bit float WAV, also with the extended header many tools write."""
    if len(raw) < 12 or raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        raise _bad("The file is not a WAV file.")
    fmt = data = None
    position = 12
    while position + 8 <= len(raw) and data is None:
        name, size = struct.unpack_from("<4sI", raw, position)
        body = raw[position + 8 : position + 8 + size]  # A recording that was cut off simply ends earlier
        if name == b"fmt ":
            fmt = body
        elif name == b"data":
            data = body
        position += 8 + size + size % 2
    if fmt is None or len(fmt) < 16 or data is None:
        raise _bad("The WAV file is incomplete.")
    kind, channels, rate, _, _, bits = struct.unpack_from("<HHIIHH", fmt)
    if kind == _EXTENSIBLE and len(fmt) >= 26:
        kind = struct.unpack_from("<H", fmt, 24)[0]
    if not 1 <= channels <= 8 or not MIN_RATE <= rate <= 384000:
        raise _bad("The WAV file has an unusual number of channels or sample rate.")
    width = bits // 8
    if (kind, bits) not in {(_PCM, 8), (_PCM, 16), (_PCM, 24), (_PCM, 32), (_FLOAT, 32), (_FLOAT, 64)}:
        raise _bad("This WAV encoding is not supported.")
    frames = len(data) // (width * channels)
    if frames == 0:
        raise _bad("The recording is empty.")
    if frames > MAX_FRAMES:
        raise AudioError("too_long", "The recording is too long.")
    data = data[: frames * width * channels]
    if kind == _FLOAT:
        samples = np.nan_to_num(np.frombuffer(data, f"<f{width}").astype(np.float32), posinf=1.0, neginf=-1.0)
    elif bits == 8:
        samples = (np.frombuffer(data, np.uint8).astype(np.float32) - 128.0) / 128.0
    elif bits == 24:
        padded = np.zeros((frames * channels, 4), np.uint8)
        padded[:, 1:] = np.frombuffer(data, np.uint8).reshape(-1, 3)
        samples = padded.view("<i4").reshape(-1).astype(np.float32) / 2147483648.0
    else:
        samples = np.frombuffer(data, f"<i{width}").astype(np.float32) / float(1 << (bits - 1))
    audio = AudioBuffer(np.clip(samples, -1.0, 1.0).reshape(-1, channels), rate)
    if channels > 2:
        audio = AudioBuffer(np.mean(audio.samples, axis=1, keepdims=True), rate)
    if rate > MAX_RATE:
        audio = resample_audio(audio, 48000)
    return audio


def write_wav_bytes(audio: AudioBuffer, bit_depth: int = 16) -> bytes:
    if bit_depth not in (16, 24):
        raise AudioError("invalid_request", "WAV files can be written with 16 or 24 bits.")
    clipped = np.clip(audio.samples, -1.0, 1.0).astype(np.float64)
    if bit_depth == 16:
        pcm = np.round(clipped * 32767.0).astype("<i2").tobytes()
    else:
        whole = np.round(clipped * 8388607.0).astype("<i4").reshape(-1, 1)
        pcm = whole.view(np.uint8).reshape(-1, 4)[:, :3].tobytes()
    if len(pcm) > 0xFFFFFF00:
        raise AudioError("too_long", "The recording is too long for a WAV file.")
    frame = audio.channels * bit_depth // 8
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF", 36 + len(pcm) + len(pcm) % 2, b"WAVE",
        b"fmt ", 16, _PCM, audio.channels, audio.sample_rate, audio.sample_rate * frame, frame, bit_depth,
        b"data", len(pcm),
    )  # fmt: skip
    return header + pcm + b"\0" * (len(pcm) % 2)


# --- FFmpeg ---------------------------------------------------------------------------------------


def find_tool(name: str) -> str | None:
    """Full path of a program on PATH. The current folder is not searched."""
    found = shutil.which(name)
    if not found:
        return None
    path = Path(found).resolve()
    listed = {Path(p).resolve() for p in os.environ.get("PATH", "").split(os.pathsep) if p and Path(p).is_absolute()}
    return str(path) if path.parent in listed or Path(found).parent.resolve() in listed else None


def _run_ffmpeg(arguments: list[str]) -> None:
    ffmpeg = find_tool("ffmpeg")
    if ffmpeg is None:
        raise AudioError("ffmpeg_missing", "This file format needs FFmpeg, which is not installed.")
    command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *arguments]
    try:
        done = subprocess.run(command, capture_output=True, timeout=FFMPEG_TIMEOUT, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired as exc:
        raise AudioError("ffmpeg_failed", "FFmpeg took too long.") from exc
    if done.returncode != 0:
        raise AudioError("bad_audio", "FFmpeg cannot read or write this audio.")


def read_audio_bytes(raw: bytes) -> AudioBuffer:
    """WAV directly; MP3, FLAC, OGG, M4A and others with FFmpeg."""
    is_wav = raw[:4] == b"RIFF" and raw[8:12] == b"WAVE"
    if is_wav:
        try:
            return read_wav_bytes(raw)
        except AudioError:
            if find_tool("ffmpeg") is None:
                raise
    with tempfile.TemporaryDirectory(prefix="voiceforge-") as folder:
        source, target = Path(folder, "input"), Path(folder, "output.wav")
        source.write_bytes(raw)
        # Only local files: a playlist inside the upload must not make FFmpeg open anything else.
        limits = ["-protocol_whitelist", "file,pipe", "-format_whitelist", "wav,mp3,flac,ogg,mov,matroska,aac,aiff,w64,asf,caf"]
        _run_ffmpeg([*limits, "-i", str(source), "-vn", "-map", "0:a:0", "-t", str(MAX_FRAMES // 48000),
                     "-c:a", "pcm_s24le", str(target)])  # fmt: skip
        return read_wav_bytes(target.read_bytes())


def write_mp3_bytes(audio: AudioBuffer, kbps: int = 192) -> bytes:
    if kbps not in (96, 128, 192, 256, 320):
        raise AudioError("invalid_request", "Unknown MP3 quality.")
    rate = min(MP3_RATES, key=lambda r: (r < audio.sample_rate, abs(r - audio.sample_rate)))
    with tempfile.TemporaryDirectory(prefix="voiceforge-") as folder:
        source, target = Path(folder, "input.wav"), Path(folder, "output.mp3")
        source.write_bytes(write_wav_bytes(audio, 24))
        _run_ffmpeg(["-i", str(source), "-ar", str(rate), "-c:a", "libmp3lame", "-b:a", f"{kbps}k", str(target)])
        return target.read_bytes()


def encode(audio: AudioBuffer, fmt: str, bit_depth: int = 16, kbps: int = 192) -> bytes:
    if fmt == "mp3":
        return write_mp3_bytes(audio, kbps)
    if fmt == "wav":
        return write_wav_bytes(audio, bit_depth)
    raise AudioError("invalid_request", "The format must be wav or mp3.")
