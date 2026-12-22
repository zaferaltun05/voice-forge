"""Audio processing on NumPy arrays: editing, filters, noise reduction and levels."""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Callable

import numpy as np

MIN_RATE, MAX_RATE = 8000, 96000
PEAK_CEILING_DBFS = -0.5
MIN_LEVEL_DBFS = -96.0


class AudioError(ValueError):
    """Input that cannot be used. `code` is translated by the interface."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class AudioBuffer:
    samples: np.ndarray  # float32, shape (frames, channels), full scale is [-1, 1]
    sample_rate: int

    @property
    def num_frames(self) -> int:
        return int(self.samples.shape[0])

    @property
    def channels(self) -> int:
        return int(self.samples.shape[1])

    @property
    def duration_sec(self) -> float:
        return self.num_frames / self.sample_rate


def _like(audio: AudioBuffer, samples: np.ndarray) -> AudioBuffer:
    return AudioBuffer(samples.astype(np.float32, copy=False), audio.sample_rate)


def _db(value: float) -> float:
    return max(MIN_LEVEL_DBFS, 20.0 * math.log10(max(value, 1e-9)))


def _rms(samples: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(samples, dtype=np.float64)))) if samples.size else 0.0


def _peak(samples: np.ndarray) -> float:
    return float(np.max(np.abs(samples))) if samples.size else 0.0


# --- Measuring ----------------------------------------------------------------------------------


def measure_stats(audio: AudioBuffer) -> dict[str, float | int]:
    return {
        "duration_sec": round(audio.duration_sec, 3),
        "sample_rate": audio.sample_rate,
        "channels": audio.channels,
        "peak_dbfs": round(_db(_peak(audio.samples)), 2),
        "rms_dbfs": round(_db(_rms(audio.samples)), 2),
    }


def compute_waveform_peaks(audio: AudioBuffer, bins: int = 240) -> list[float]:
    """Highest level in each of `bins` equal parts, over all channels."""
    if audio.num_frames == 0 or bins <= 0:
        return [0.0] * max(1, bins)
    level = np.max(np.abs(audio.samples), axis=1)
    edges = np.linspace(0, level.shape[0], bins, endpoint=False, dtype=np.int64)
    return [round(min(1.0, float(v)), 4) for v in np.maximum.reduceat(level, edges)]


# --- Editing ------------------------------------------------------------------------------------


def _range(audio: AudioBuffer, start_ms: float, end_ms: float | None) -> tuple[int, int]:
    start = max(0, round(start_ms / 1000.0 * audio.sample_rate))
    end = audio.num_frames if end_ms is None else min(audio.num_frames, round(end_ms / 1000.0 * audio.sample_rate))
    if end <= start:
        raise AudioError("bad_range", "The end of the range must be after its start and inside the recording.")
    return start, end


def trim_audio(audio: AudioBuffer, start_ms: float, end_ms: float | None = None) -> AudioBuffer:
    """Keep only the part between start and end."""
    start, end = _range(audio, start_ms, end_ms)
    return _like(audio, audio.samples[start:end].copy())


def _crossfade(left: np.ndarray, right: np.ndarray, frames: int) -> np.ndarray:
    frames = min(frames, left.shape[0], right.shape[0])
    if frames <= 0:
        return np.concatenate([left, right])
    ramp = np.linspace(0.0, 1.0, frames, endpoint=False, dtype=np.float32)[:, None]
    mixed = left[-frames:] * (1.0 - ramp) + right[:frames] * ramp
    return np.concatenate([left[:-frames], mixed, right[frames:]])


def cut_range(audio: AudioBuffer, start_ms: float, end_ms: float, fade_ms: float = 5.0) -> AudioBuffer:
    """Remove the part between start and end. A short crossfade at the seam avoids a click."""
    start, end = _range(audio, start_ms, end_ms)
    if start == 0 and end == audio.num_frames:
        raise AudioError("nothing_left", "Cutting everything would leave an empty recording.")
    fade = round(fade_ms / 1000.0 * audio.sample_rate)
    return _like(audio, _crossfade(audio.samples[:start], audio.samples[end:], fade))


def join_audio(first: AudioBuffer, second: AudioBuffer, gap_ms: float = 0.0) -> AudioBuffer:
    """Append `second`, converted to the format of `first`, after a pause of `gap_ms`."""
    second = resample_audio(convert_channels(second, first.channels), first.sample_rate)
    gap = np.zeros((round(gap_ms / 1000.0 * first.sample_rate), first.channels), dtype=np.float32)
    return _like(first, np.concatenate([first.samples, gap, second.samples]))


def silence(ms: float, sample_rate: int, channels: int = 1) -> AudioBuffer:
    return AudioBuffer(np.zeros((round(ms / 1000.0 * sample_rate), channels), dtype=np.float32), sample_rate)


# --- Conversion ---------------------------------------------------------------------------------


def convert_channels(audio: AudioBuffer, target_channels: int) -> AudioBuffer:
    if target_channels not in (1, 2):
        raise AudioError("invalid_request", "Only mono and stereo output is supported.")
    if target_channels == audio.channels:
        return _like(audio, audio.samples.copy())
    mono = np.mean(audio.samples, axis=1, keepdims=True)
    return _like(audio, np.repeat(mono, target_channels, axis=1))


def _filter_in_blocks(audio: AudioBuffer, up: int, down: int, shape: Callable[[np.ndarray, int], np.ndarray]) -> np.ndarray:
    """Change the spectrum with `shape(spectrum, new_size)` and the length by up/down. Works on overlapping
    blocks and keeps only their middle, so that long recordings need neither much memory nor much time."""
    margin = -(-16384 // down) * down
    block = -(-(1 << 20) // down) * down
    size = block + 2 * margin
    new_margin, new_block, new_size = (n // down * up for n in (margin, block, size))
    total = max(1, round(audio.num_frames * up / down))
    out = np.zeros((total, audio.channels), dtype=np.float32)
    for ch in range(audio.channels):
        padded = np.pad(audio.samples[:, ch], (margin, margin + block), mode="edge")
        for index, start in enumerate(range(0, audio.num_frames, block)):
            spectrum = np.fft.rfft(padded[start : start + size], n=size)
            piece = np.fft.irfft(shape(spectrum, new_size), n=new_size)[new_margin : new_margin + new_block]
            target = out[index * new_block : (index + 1) * new_block, ch]
            target[:] = piece[: target.shape[0]]
    return out


def resample_audio(audio: AudioBuffer, target_sr: int) -> AudioBuffer:
    """Band-limited conversion in the frequency domain: nothing above the new limit folds back as noise."""
    if not MIN_RATE <= target_sr <= MAX_RATE:
        raise AudioError("invalid_request", f"The sample rate must be between {MIN_RATE} and {MAX_RATE} Hz.")
    if target_sr == audio.sample_rate or audio.num_frames == 0:
        return AudioBuffer(audio.samples.copy(), target_sr)
    common = math.gcd(audio.sample_rate, target_sr)
    up, down = target_sr // common, audio.sample_rate // common

    def limit_band(spectrum: np.ndarray, new_size: int) -> np.ndarray:
        spectrum = spectrum[: new_size // 2 + 1] * (up / down)
        if up < down:
            fade = spectrum.shape[0] // 50
            spectrum[-fade:] *= np.linspace(1.0, 0.0, fade)
        return spectrum

    return AudioBuffer(_filter_in_blocks(audio, up, down, limit_band), target_sr)


# --- Filters ------------------------------------------------------------------------------------


def highpass_filter(audio: AudioBuffer, cutoff_hz: float = 80.0) -> AudioBuffer:
    """Zero-phase high-pass with 12 dB per octave, against rumble and offset."""
    if cutoff_hz <= 0 or audio.num_frames < 16:
        return _like(audio, audio.samples.copy())

    def remove_low(spectrum: np.ndarray, size: int) -> np.ndarray:
        freqs = np.arange(spectrum.shape[0]) * (audio.sample_rate / size)
        return spectrum / np.sqrt(1.0 + (cutoff_hz / np.maximum(freqs, 1e-3)) ** 4)

    return _like(audio, _filter_in_blocks(audio, 1, 1, remove_low))


def spectral_denoise(audio: AudioBuffer, strength: float = 0.75, frame_size: int = 1024) -> AudioBuffer:
    """Spectral subtraction. The steady noise is estimated from the quietest 15 % of the frames."""
    strength = min(1.0, float(strength))
    if strength <= 0.0 or audio.num_frames < frame_size:
        return _like(audio, audio.samples.copy())
    hop = frame_size // 4
    # The square root of a periodic Hann window, used before and after, adds up to a constant.
    window = np.sqrt(0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(frame_size) / frame_size)).astype(np.float32)
    overlap_gain = frame_size / hop / 2.0
    over = 1.0 + 1.8 * strength
    floor = 0.08 * (1.0 - 0.5 * strength)
    out = np.empty_like(audio.samples)

    for ch in range(audio.channels):
        # A full frame of padding on both sides, so that every sample is covered by all overlapping frames.
        tail = frame_size + (-audio.num_frames) % hop
        padded = np.pad(audio.samples[:, ch], (frame_size, tail))
        frames = np.lib.stride_tricks.sliding_window_view(padded, frame_size)[::hop]
        blocks = [slice(i, i + 2048) for i in range(0, frames.shape[0], 2048)]  # Bounds memory for long files

        energy = np.concatenate([np.mean(np.square(frames[b]), axis=1) for b in blocks])
        edge = frame_size // hop
        inner = np.arange(edge, frames.shape[0] - edge)
        audible = inner[energy[inner] > 1e-10]  # Digital silence says nothing about the noise
        if audible.size == 0:
            out[:, ch] = audio.samples[:, ch]
            continue
        quiet = audible[np.argsort(energy[audible])[: max(2, round(audible.size * 0.15))]]
        noise = np.zeros(frame_size // 2 + 1)
        for i in range(0, quiet.size, 2048):
            noise += np.sum(np.abs(np.fft.rfft(frames[quiet[i : i + 2048]] * window, axis=1)), axis=0)
        noise /= quiet.size

        rebuilt = np.zeros(padded.shape[0] + frame_size, dtype=np.float64)
        for block in blocks:
            spectra = np.fft.rfft(frames[block] * window, axis=1)
            magnitude = np.abs(spectra)
            gain = np.maximum(1.0 - over * noise / np.maximum(magnitude, 1e-12), floor)
            cleaned = np.fft.irfft(spectra * gain, n=frame_size, axis=1) * window
            for lane in range(edge):  # Frames of one lane do not overlap and can be added in one go
                part = cleaned[lane::edge]
                start = (block.start + lane) * hop
                rebuilt[start : start + part.size] += part.reshape(-1)
        out[:, ch] = rebuilt[frame_size : frame_size + audio.num_frames] / overlap_gain
    return _like(audio, out)


# --- Levels -------------------------------------------------------------------------------------


def limit_peaks(audio: AudioBuffer, ceiling: float) -> AudioBuffer:
    """Turn loud moments down smoothly so that no sample is above `ceiling`; the rest stays untouched."""
    level = np.max(np.abs(audio.samples), axis=1) if audio.num_frames else np.zeros(0)
    if _peak(level) <= ceiling:
        return _like(audio, audio.samples.copy())
    block = max(1, audio.sample_rate // 500)  # 2 ms
    peaks = np.maximum.reduceat(level, np.arange(0, level.shape[0], block))
    gains = np.minimum(1.0, ceiling / np.maximum(peaks, 1e-9))
    # Each corner of the gain curve uses the lowest gain nearby. Between two corners the curve is
    # straight, so it is never above the gain that the block between them needs.
    reach = 3
    padded = np.pad(gains, (reach, reach), mode="edge")
    corners = np.min(np.lib.stride_tricks.sliding_window_view(padded, 2 * reach), axis=1)
    curve = np.interp(np.arange(level.shape[0]) / block, np.arange(corners.shape[0]), corners)
    return _like(audio, np.clip(audio.samples * curve[:, None], -ceiling, ceiling))


def normalize_audio(audio: AudioBuffer, mode: str = "peak", target_dbfs: float = -1.0) -> AudioBuffer:
    """Bring the highest peak (`peak`) or the average level (`rms`) to the target without clipping."""
    if mode not in ("peak", "rms"):
        raise AudioError("invalid_request", "Unknown normalization.")
    peak = _peak(audio.samples)
    if peak < 1e-6:
        return _like(audio, audio.samples.copy())
    target = 10.0 ** (target_dbfs / 20.0)
    if mode == "peak":
        return _like(audio, audio.samples * (min(1.0, target) / peak))
    ceiling = 10.0 ** (PEAK_CEILING_DBFS / 20.0)
    result = audio
    for _ in range(4):  # The limiter takes some level away again, so a few rounds come closer to the target
        gain = target / _rms(result.samples)
        if abs(gain - 1.0) < 0.005:
            break
        result = limit_peaks(_like(result, result.samples * gain), ceiling)
    return result


# --- Everything at once -------------------------------------------------------------------------


@dataclass
class EffectOptions:
    highpass_hz: float = 0.0
    denoise_strength: float = 0.0
    normalize_mode: str = "none"
    target_dbfs: float = -1.0
    target_channels: int | None = None
    target_sample_rate: int | None = None


def apply_effects(audio: AudioBuffer, options: EffectOptions) -> AudioBuffer:
    """Levels come last, so that the measured target is what ends up in the file."""
    if options.target_channels:
        audio = convert_channels(audio, options.target_channels)
    if options.highpass_hz > 0:
        audio = highpass_filter(audio, options.highpass_hz)
    if options.denoise_strength > 0:
        audio = spectral_denoise(audio, options.denoise_strength)
    if options.target_sample_rate:
        audio = resample_audio(audio, options.target_sample_rate)
    if options.normalize_mode != "none":
        audio = normalize_audio(audio, options.normalize_mode, options.target_dbfs)
    return audio


def generate_demo_signal(sample_rate: int = 22050, duration_sec: float = 2.0, add_noise: bool = True) -> AudioBuffer:
    """Two humming tones with steady noise, to try the tools without a recording. This is not speech."""
    t = np.linspace(0.0, duration_sec, int(sample_rate * duration_sec), endpoint=False)
    envelope = np.exp(-(((t - 0.55) / 0.22) ** 2)) + 0.85 * np.exp(-(((t - 1.35) / 0.26) ** 2))
    phase = 2.0 * np.pi * 155.0 * t - 18.0 / 2.5 * np.cos(2.0 * np.pi * 2.5 * t)
    voice = 0.55 * np.sin(phase) + 0.28 * np.sin(2.0 * phase) + 0.14 * np.sin(3.0 * phase)
    signal = voice * envelope * 0.45
    if add_noise:
        signal = signal + np.random.default_rng(42).normal(0.0, 0.045, size=t.shape)
    return AudioBuffer(np.clip(signal, -1.0, 1.0).astype(np.float32).reshape(-1, 1), sample_rate)
