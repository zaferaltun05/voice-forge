from __future__ import annotations

from dataclasses import dataclass
import io
import math
import wave
import numpy as np


@dataclass
class AudioBuffer:
    samples: np.ndarray  # float32 shape (N, C) in [-1.0, 1.0]
    sample_rate: int

    @property
    def num_frames(self) -> int:
        return int(self.samples.shape[0])

    @property
    def channels(self) -> int:
        return int(self.samples.shape[1])

    @property
    def duration_sec(self) -> float:
        return self.num_frames / float(self.sample_rate) if self.sample_rate > 0 else 0.0


def read_wav_bytes(raw: bytes) -> AudioBuffer:
    """Decode 8/16/24/32-bit PCM WAV bytes into normalized float32 AudioBuffer (N, C)."""
    with wave.open(io.BytesIO(raw), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        sample_rate = wf.getframerate()
        nframes = wf.getnframes()
        pcm = wf.readframes(nframes)

    if sampwidth == 1:
        arr = (np.frombuffer(pcm, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif sampwidth == 2:
        arr = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    elif sampwidth == 3:
        b = np.frombuffer(pcm, dtype=np.uint8).reshape(-1, 3)
        signed = (b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16))
        signed = np.where(signed >= 0x800000, signed - 0x1000000, signed)
        arr = signed.astype(np.float32) / 8388608.0
    elif sampwidth == 4:
        arr = np.frombuffer(pcm, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"Unsupported WAV sample width: {sampwidth} bytes.")

    arr = arr.reshape(-1, channels)
    return AudioBuffer(samples=np.clip(arr, -1.0, 1.0).astype(np.float32), sample_rate=sample_rate)


def write_wav_bytes(audio: AudioBuffer, bit_depth: int = 16) -> bytes:
    """Encode float32 AudioBuffer into 16-bit or 24-bit PCM WAV bytes."""
    clipped = np.clip(audio.samples, -1.0, 1.0)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(audio.channels)
        wf.setframerate(audio.sample_rate)
        if bit_depth == 16:
            wf.setsampwidth(2)
            pcm = np.round(clipped * 32767.0).astype("<i2").tobytes()
            wf.writeframes(pcm)
        elif bit_depth == 24:
            wf.setsampwidth(3)
            scaled = np.round(clipped * 8388607.0).astype("<i4").reshape(-1)
            raw = np.empty((scaled.shape[0], 3), dtype=np.uint8)
            raw[:, 0] = scaled & 0xFF
            raw[:, 1] = (scaled >> 8) & 0xFF
            raw[:, 2] = (scaled >> 16) & 0xFF
            wf.writeframes(raw.tobytes())
        else:
            raise ValueError(f"Unsupported bit depth: {bit_depth}. Use 16 or 24.")
    return buf.getvalue()


def measure_stats(audio: AudioBuffer) -> dict[str, float | int]:
    """Measure real peak dBFS, RMS dBFS, duration, sample rate, and channels."""
    if audio.num_frames == 0:
        return {
            "duration_sec": 0.0,
            "sample_rate": audio.sample_rate,
            "channels": audio.channels,
            "peak_dbfs": -96.0,
            "rms_dbfs": -96.0,
        }
    peak = float(np.max(np.abs(audio.samples)))
    rms = float(np.sqrt(np.mean(audio.samples ** 2)))
    peak_db = 20.0 * math.log10(max(peak, 1e-5))
    rms_db = 20.0 * math.log10(max(rms, 1e-5))
    return {
        "duration_sec": round(audio.duration_sec, 3),
        "sample_rate": audio.sample_rate,
        "channels": audio.channels,
        "peak_dbfs": round(peak_db, 2),
        "rms_dbfs": round(rms_db, 2),
    }


def compute_waveform_peaks(audio: AudioBuffer, bins: int = 240) -> list[float]:
    """Compute normalized peak envelope [0..1] across `bins` segments for canvas rendering."""
    if audio.num_frames == 0 or bins <= 0:
        return [0.0] * max(1, bins)
    mono = np.mean(np.abs(audio.samples), axis=1)
    edges = np.linspace(0, mono.shape[0], bins + 1, dtype=np.int64)
    peaks: list[float] = []
    for i in range(bins):
        s, e = int(edges[i]), int(edges[i + 1])
        val = float(np.max(mono[s:e])) if e > s else 0.0
        peaks.append(round(min(1.0, val), 4))
    return peaks


def trim_audio(audio: AudioBuffer, start_ms: float, end_ms: float | None = None) -> AudioBuffer:
    """Keep audio strictly between start_ms and end_ms."""
    s_idx = max(0, int(round((start_ms / 1000.0) * audio.sample_rate)))
    e_idx = audio.num_frames if end_ms is None else min(audio.num_frames, int(round((end_ms / 1000.0) * audio.sample_rate)))
    if e_idx <= s_idx:
        raise ValueError("Trim end time must be greater than start time.")
    return AudioBuffer(samples=audio.samples[s_idx:e_idx].copy(), sample_rate=audio.sample_rate)


def cut_range(audio: AudioBuffer, start_ms: float, end_ms: float) -> AudioBuffer:
    """Remove the region [start_ms, end_ms] and splice remaining audio cleanly."""
    s_idx = max(0, int(round((start_ms / 1000.0) * audio.sample_rate)))
    e_idx = min(audio.num_frames, int(round((end_ms / 1000.0) * audio.sample_rate)))
    if e_idx <= s_idx:
        return AudioBuffer(samples=audio.samples.copy(), sample_rate=audio.sample_rate)
    out = np.concatenate([audio.samples[:s_idx], audio.samples[e_idx:]], axis=0)
    return AudioBuffer(samples=out, sample_rate=audio.sample_rate)


def convert_channels(audio: AudioBuffer, target_channels: int) -> AudioBuffer:
    if target_channels == audio.channels:
        return AudioBuffer(samples=audio.samples.copy(), sample_rate=audio.sample_rate)
    if target_channels == 1:
        mono = np.mean(audio.samples, axis=1, keepdims=True).astype(np.float32)
        return AudioBuffer(samples=mono, sample_rate=audio.sample_rate)
    if target_channels == 2 and audio.channels == 1:
        stereo = np.repeat(audio.samples, 2, axis=1).astype(np.float32)
        return AudioBuffer(samples=stereo, sample_rate=audio.sample_rate)
    raise ValueError(f"Unsupported channel conversion: {audio.channels} -> {target_channels}")


def resample_audio(audio: AudioBuffer, target_sr: int) -> AudioBuffer:
    """Linear-interpolated resampler for clean sample rate conversion."""
    if target_sr == audio.sample_rate or audio.num_frames == 0:
        return AudioBuffer(samples=audio.samples.copy(), sample_rate=target_sr)
    if target_sr < 8000 or target_sr > 96000:
        raise ValueError("Target sample rate must be between 8000 and 96000 Hz.")
    new_len = max(1, int(round(audio.num_frames * (target_sr / float(audio.sample_rate)))))
    old_x = np.linspace(0.0, 1.0, audio.num_frames, dtype=np.float64)
    new_x = np.linspace(0.0, 1.0, new_len, dtype=np.float64)
    out = np.empty((new_len, audio.channels), dtype=np.float32)
    for ch in range(audio.channels):
        out[:, ch] = np.interp(new_x, old_x, audio.samples[:, ch]).astype(np.float32)
    return AudioBuffer(samples=out, sample_rate=target_sr)


def highpass_filter(audio: AudioBuffer, cutoff_hz: float = 80.0) -> AudioBuffer:
    """Zero-phase FFT high-pass rumble filter."""
    if cutoff_hz <= 0 or audio.num_frames < 16:
        return AudioBuffer(samples=audio.samples.copy(), sample_rate=audio.sample_rate)
    out = np.empty_like(audio.samples)
    freqs = np.fft.rfftfreq(audio.num_frames, d=1.0 / audio.sample_rate)
    # Smooth Butterworth-like rolloff mask
    mask = 1.0 / np.sqrt(1.0 + (cutoff_hz / np.maximum(freqs, 1e-3)) ** 4)
    mask[0] = 0.0
    for ch in range(audio.channels):
        spec = np.fft.rfft(audio.samples[:, ch])
        out[:, ch] = np.fft.irfft(spec * mask, n=audio.num_frames).astype(np.float32)
    return AudioBuffer(samples=np.clip(out, -1.0, 1.0), sample_rate=audio.sample_rate)


def spectral_denoise(audio: AudioBuffer, strength: float = 0.75, frame_size: int = 1024) -> AudioBuffer:
    """
    STFT Spectral Subtraction noise reduction (Hann window, 50% overlap-add).
    Estimates stationary noise floor from the quietest 15% of frames and attenuates
    background hiss while preserving speech harmonics.
    """
    if strength <= 0.0 or audio.num_frames < frame_size:
        return AudioBuffer(samples=audio.samples.copy(), sample_rate=audio.sample_rate)

    strength = max(0.0, min(1.0, float(strength)))
    hop = frame_size // 2
    window = np.hanning(frame_size).astype(np.float32)
    out = np.zeros_like(audio.samples)

    for ch in range(audio.channels):
        sig = audio.samples[:, ch]
        pad_len = (hop - (len(sig) % hop)) % hop + frame_size
        padded = np.pad(sig, (0, pad_len), mode="constant")
        num_frames = (len(padded) - frame_size) // hop + 1

        # Build STFT frames
        spectra = np.empty((num_frames, frame_size // 2 + 1), dtype=np.complex64)
        energies = np.empty(num_frames, dtype=np.float32)
        for i in range(num_frames):
            seg = padded[i * hop : i * hop + frame_size] * window
            sp = np.fft.rfft(seg)
            spectra[i] = sp
            energies[i] = float(np.mean(np.abs(sp) ** 2))

        # Estimate noise magnitude from quietest 15% non-silent frames (excluding zero-padding)
        real_frames = max(2, (len(sig) - frame_size) // hop + 1)
        k = max(2, int(round(real_frames * 0.15)))
        quiet_idx = np.argsort(energies[:real_frames])[:k]
        noise_mag = np.mean(np.abs(spectra[quiet_idx]), axis=0)

        # Oversubtraction + spectral floor to avoid musical noise artifacts
        alpha = 1.0 + 1.8 * strength
        floor = 0.08 * (1.0 - 0.5 * strength)
        reconstructed = np.zeros_like(padded)
        win_sum = np.zeros_like(padded)

        for i in range(num_frames):
            mag = np.abs(spectra[i])
            phase = np.angle(spectra[i])
            clean_mag = np.maximum(mag - alpha * noise_mag, floor * mag)
            clean_spec = clean_mag * np.exp(1j * phase)
            frame_time = np.fft.irfft(clean_spec, n=frame_size).astype(np.float32) * window
            start = i * hop
            reconstructed[start : start + frame_size] += frame_time
            win_sum[start : start + frame_size] += window * window

        nz = win_sum > 1e-6
        reconstructed[nz] /= win_sum[nz]
        out[:, ch] = np.clip(reconstructed[: len(sig)], -1.0, 1.0)

    return AudioBuffer(samples=out, sample_rate=audio.sample_rate)


def normalize_audio(
    audio: AudioBuffer,
    mode: str = "peak",
    target_dbfs: float = -1.0,
) -> AudioBuffer:
    """
    Normalize audio to target Peak dBFS (default -1.0 dBFS) or RMS loudness (e.g. -16.0 dBFS)
    with a brickwall peak guard at -0.5 dBFS to prevent clipping.
    """
    if audio.num_frames == 0:
        return AudioBuffer(samples=audio.samples.copy(), sample_rate=audio.sample_rate)

    peak = float(np.max(np.abs(audio.samples)))
    if peak < 1e-6:
        return AudioBuffer(samples=audio.samples.copy(), sample_rate=audio.sample_rate)

    target_lin = 10.0 ** (target_dbfs / 20.0)
    if mode == "rms":
        rms = float(np.sqrt(np.mean(audio.samples ** 2)))
        gain = target_lin / max(rms, 1e-6)
        scaled = audio.samples * gain
        # Soft-limit ceiling at -0.5 dBFS (~0.944) so RMS boost never hard-clips
        ceiling = 10.0 ** (-0.5 / 20.0)
        new_peak = float(np.max(np.abs(scaled)))
        if new_peak > ceiling:
            scaled = np.tanh(scaled / ceiling) * ceiling
        return AudioBuffer(samples=np.clip(scaled, -1.0, 1.0).astype(np.float32), sample_rate=audio.sample_rate)

    # Peak normalization
    gain = target_lin / peak
    scaled = np.clip(audio.samples * gain, -1.0, 1.0).astype(np.float32)
    return AudioBuffer(samples=scaled, sample_rate=audio.sample_rate)


def generate_demo_voice_signal(sample_rate: int = 22050, duration_sec: float = 2.0, add_noise: bool = True) -> AudioBuffer:
    """Generate a clean synthetic vocal-formant test signal with optional stationary noise for testing."""
    t = np.linspace(0.0, duration_sec, int(sample_rate * duration_sec), endpoint=False, dtype=np.float32)
    # Speech-like modulated harmonic envelope with short silence gaps
    envelope = (
        np.exp(-((t - 0.55) / 0.22) ** 2)
        + 0.85 * np.exp(-((t - 1.35) / 0.26) ** 2)
    ).astype(np.float32)
    f0 = 155.0 + 18.0 * np.sin(2.0 * np.pi * 2.5 * t)
    voice = (
        0.55 * np.sin(2.0 * np.pi * f0 * t)
        + 0.28 * np.sin(2.0 * np.pi * 2.0 * f0 * t)
        + 0.14 * np.sin(2.0 * np.pi * 3.0 * f0 * t)
    ) * envelope * 0.45

    if add_noise:
        rng = np.random.default_rng(42)
        noise = rng.normal(0.0, 0.045, size=t.shape).astype(np.float32)
        sig = voice + noise
    else:
        sig = voice

    return AudioBuffer(samples=np.clip(sig, -1.0, 1.0).reshape(-1, 1), sample_rate=sample_rate)
