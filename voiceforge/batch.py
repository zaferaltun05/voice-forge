from __future__ import annotations

from dataclasses import dataclass, field
import io
from pathlib import Path
import re
import zipfile

from .dsp import (
    convert_channels,
    highpass_filter,
    normalize_audio,
    read_wav_bytes,
    resample_audio,
    spectral_denoise,
    write_wav_bytes,
)


@dataclass
class BatchAudioOptions:
    denoise_strength: float = 0.0
    highpass_hz: float = 0.0
    normalize_mode: str = "none"  # "none" | "peak" | "rms"
    target_dbfs: float = -1.0
    target_sample_rate: int | None = None
    target_channels: int | None = None
    bit_depth: int = 16


@dataclass
class BatchAudioItem:
    filename: str
    ok: bool
    size_bytes: int = 0
    error: str | None = None


@dataclass
class BatchAudioSummary:
    total: int
    completed: int
    failed: int
    items: list[BatchAudioItem] = field(default_factory=list)


def _safe_stem(name: str) -> str:
    stem = Path(name).stem
    return re.sub(r"[^A-Za-z0-9_-]+", "-", stem).strip("-") or "audio"


def process_batch_wavs(
    files: list[tuple[str, bytes]],
    options: BatchAudioOptions,
    output_dir: Path | None = None,
) -> tuple[BatchAudioSummary, bytes | None]:
    """Process and convert multiple WAV files non-destructively into a ZIP or output folder."""
    summary = BatchAudioSummary(total=len(files), completed=0, failed=0)
    zip_buf: io.BytesIO | None = None
    zf: zipfile.ZipFile | None = None

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
    else:
        zip_buf = io.BytesIO()
        zf = zipfile.ZipFile(zip_buf, mode="w", compression=zipfile.ZIP_DEFLATED)

    try:
        for orig_name, raw_bytes in files:
            out_name = f"{_safe_stem(orig_name)}_processed.wav"
            try:
                audio = read_wav_bytes(raw_bytes)
                if options.highpass_hz > 0:
                    audio = highpass_filter(audio, options.highpass_hz)
                if options.denoise_strength > 0:
                    audio = spectral_denoise(audio, options.denoise_strength)
                if options.normalize_mode in ("peak", "rms"):
                    audio = normalize_audio(audio, mode=options.normalize_mode, target_dbfs=options.target_dbfs)
                if options.target_channels in (1, 2):
                    audio = convert_channels(audio, options.target_channels)
                if options.target_sample_rate:
                    audio = resample_audio(audio, options.target_sample_rate)

                out_bytes = write_wav_bytes(audio, bit_depth=options.bit_depth)

                if output_dir is not None:
                    target = output_dir / out_name
                    c = 1
                    while target.exists():
                        target = output_dir / f"{_safe_stem(orig_name)}_processed_{c:03d}.wav"
                        c += 1
                    target.write_bytes(out_bytes)
                    out_name = target.name
                elif zf is not None:
                    zf.writestr(out_name, out_bytes)

                summary.completed += 1
                summary.items.append(BatchAudioItem(filename=out_name, ok=True, size_bytes=len(out_bytes)))
            except Exception as exc:
                summary.failed += 1
                summary.items.append(BatchAudioItem(filename=out_name, ok=False, error=str(exc)))
    finally:
        if zf is not None:
            zf.close()

    return summary, (zip_buf.getvalue() if zip_buf is not None else None)
