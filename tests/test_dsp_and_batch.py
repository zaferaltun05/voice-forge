import io
import zipfile
import numpy as np

from voiceforge.batch import BatchAudioOptions, process_batch_wavs
from voiceforge.dsp import (
    AudioBuffer,
    compute_waveform_peaks,
    convert_channels,
    cut_range,
    generate_demo_voice_signal,
    highpass_filter,
    measure_stats,
    normalize_audio,
    read_wav_bytes,
    resample_audio,
    spectral_denoise,
    trim_audio,
    write_wav_bytes,
)


def test_wav_roundtrip_16bit_and_24bit():
    demo = generate_demo_voice_signal(22050, 0.5, add_noise=False)
    for depth in (16, 24):
        raw = write_wav_bytes(demo, bit_depth=depth)
        decoded = read_wav_bytes(raw)
        assert decoded.sample_rate == 22050
        assert decoded.channels == 1
        assert decoded.num_frames == demo.num_frames
        assert np.max(np.abs(decoded.samples - demo.samples)) < 0.001


def test_spectral_denoise_reduces_stationary_noise_floor():
    noisy = generate_demo_voice_signal(22050, 2.0, add_noise=True)
    cleaned = spectral_denoise(noisy, strength=0.85)
    # First 150ms is pure stationary noise before the vocal envelope peaks
    quiet_before = float(np.sqrt(np.mean(noisy.samples[:3000] ** 2)))
    quiet_after = float(np.sqrt(np.mean(cleaned.samples[:3000] ** 2)))
    assert quiet_after < quiet_before * 0.5


def test_highpass_attenuates_low_frequency_rumble():
    sr = 22050
    t = np.linspace(0, 1.0, sr, endpoint=False, dtype=np.float32)
    rumble = (0.5 * np.sin(2 * np.pi * 30.0 * t)).reshape(-1, 1)
    voice = (0.5 * np.sin(2 * np.pi * 600.0 * t)).reshape(-1, 1)
    hp_rumble = highpass_filter(AudioBuffer(rumble, sr), cutoff_hz=100.0)
    hp_voice = highpass_filter(AudioBuffer(voice, sr), cutoff_hz=100.0)
    assert np.sqrt(np.mean(hp_rumble.samples ** 2)) < 0.1
    assert np.sqrt(np.mean(hp_voice.samples ** 2)) > 0.30


def test_peak_and_rms_normalization():
    quiet = AudioBuffer(generate_demo_voice_signal(22050, 1.0, False).samples * 0.15, 22050)
    peak_norm = normalize_audio(quiet, mode="peak", target_dbfs=-1.0)
    assert abs(measure_stats(peak_norm)["peak_dbfs"] - (-1.0)) < 0.2

    rms_norm = normalize_audio(quiet, mode="rms", target_dbfs=-16.0)
    stats = measure_stats(rms_norm)
    assert stats["peak_dbfs"] <= -0.45  # Never clips
    assert stats["rms_dbfs"] > measure_stats(quiet)["rms_dbfs"] + 8.0


def test_trim_cut_channels_resample_and_waveform_peaks():
    buf = generate_demo_voice_signal(22050, 1.0, False)
    trimmed = trim_audio(buf, 200.0, 700.0)
    assert abs(trimmed.duration_sec - 0.5) < 0.01

    cut = cut_range(buf, 300.0, 600.0)
    assert abs(cut.duration_sec - 0.7) < 0.01

    stereo = convert_channels(buf, 2)
    assert stereo.channels == 2
    back_mono = convert_channels(stereo, 1)
    assert back_mono.channels == 1

    resampled = resample_audio(buf, 44100)
    assert resampled.sample_rate == 44100
    assert abs(resampled.duration_sec - 1.0) < 0.01

    peaks = compute_waveform_peaks(buf, bins=100)
    assert len(peaks) == 100 and max(peaks) > 0.2


def test_batch_audio_processing_zip():
    wav1 = write_wav_bytes(generate_demo_voice_signal(22050, 0.8, True))
    wav2 = write_wav_bytes(generate_demo_voice_signal(22050, 0.6, True))
    opts = BatchAudioOptions(
        denoise_strength=0.7,
        highpass_hz=80.0,
        normalize_mode="peak",
        target_dbfs=-1.0,
        target_sample_rate=44100,
        target_channels=1,
        bit_depth=16,
    )
    summary, zbytes = process_batch_wavs([("clip1.wav", wav1), ("clip2.wav", wav2)], opts)
    assert summary.total == 2 and summary.completed == 2 and summary.failed == 0
    assert zbytes is not None
    with zipfile.ZipFile(io.BytesIO(zbytes), "r") as zf:
        assert len(zf.namelist()) == 2
        out_audio = read_wav_bytes(zf.read(zf.namelist()[0]))
        assert out_audio.sample_rate == 44100
        assert out_audio.channels == 1
