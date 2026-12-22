import numpy as np
import pytest

from voiceforge.dsp import (
    AudioBuffer,
    AudioError,
    EffectOptions,
    apply_effects,
    compute_waveform_peaks,
    convert_channels,
    cut_range,
    generate_demo_signal,
    highpass_filter,
    join_audio,
    measure_stats,
    normalize_audio,
    resample_audio,
    spectral_denoise,
    trim_audio,
)

SR = 22050


def tone(freq, seconds=1.0, level=0.5, sr=SR, channels=1):
    t = np.arange(int(sr * seconds)) / sr
    return AudioBuffer(np.repeat((level * np.sin(2 * np.pi * freq * t)).astype(np.float32)[:, None], channels, 1), sr)


def rms(samples):
    return float(np.sqrt(np.mean(np.square(samples))))


def test_denoise_lowers_the_noise_and_keeps_the_voice():
    clean, noisy = generate_demo_signal(add_noise=False), generate_demo_signal()
    result = spectral_denoise(noisy, 0.85)
    assert rms(result.samples[:3000]) < 0.2 * rms(noisy.samples[:3000])
    loud = slice(int(0.4 * SR), int(0.7 * SR))
    assert rms(result.samples[loud] - clean.samples[loud]) < rms(noisy.samples[loud] - clean.samples[loud])


def test_denoise_has_no_click_at_the_edges():
    noise = AudioBuffer(np.random.default_rng(1).normal(0, 0.05, (SR, 1)).astype(np.float32), SR)
    result = spectral_denoise(noise, 1.0).samples
    assert np.max(np.abs(result[:64])) < 0.05 and np.max(np.abs(result[-64:])) < 0.05


def test_denoise_measures_noise_next_to_digital_silence():
    """Speech from a synthesizer or a noise gate has gaps of zeros; they must not count as the noise."""
    noisy = generate_demo_signal()
    padded = AudioBuffer(np.concatenate([np.zeros((SR * 2, 1), np.float32), noisy.samples]), SR)
    result = spectral_denoise(padded, 0.85)
    assert rms(result.samples[2 * SR + 1500 : 2 * SR + 3500]) < 0.2 * rms(noisy.samples[1500:3500])


def test_denoise_leaves_silence_alone():
    silent = AudioBuffer(np.zeros((SR, 2), np.float32), SR)
    assert not spectral_denoise(silent, 1.0).samples.any()


def test_highpass_removes_rumble_only():
    middle = slice(SR // 4, -SR // 4)
    assert rms(highpass_filter(tone(20), 100).samples[middle]) < 0.03
    assert rms(highpass_filter(tone(1000), 100).samples[middle]) == pytest.approx(rms(tone(1000).samples), rel=0.02)


def test_resampling_keeps_tones_and_does_not_fold_high_ones():
    high = resample_audio(tone(15000, sr=48000), 16000)  # Cannot exist at 16 kHz
    assert rms(high.samples[800:-800]) < 0.002
    for source, target in ((44100, 48000), (22050, 44100), (48000, 22050)):
        result = resample_audio(tone(440, sr=source), target)
        expected = tone(440, sr=target)
        assert result.num_frames == pytest.approx(expected.num_frames, abs=1)
        middle = slice(target // 10, -target // 10)
        length = min(result.num_frames, expected.num_frames)
        assert np.max(np.abs(result.samples[:length][middle] - expected.samples[:length][middle])) < 0.01


def test_long_recordings_have_no_seams_between_blocks():
    clip = tone(440, 60.0, sr=48000)
    middle = slice(4000, -4000)
    result = resample_audio(clip, 44100).samples[middle]
    assert np.max(np.abs(result - tone(440, 60.0, sr=44100).samples[middle])) < 0.002
    assert np.max(np.abs(highpass_filter(clip, 20).samples[middle] - clip.samples[middle])) < 0.002


@pytest.mark.parametrize("target", [-16.0, -20.0])
def test_rms_normalization_reaches_the_target_without_clipping(target):
    for quiet in (0.02, 0.3):
        source = generate_demo_signal()
        result = normalize_audio(AudioBuffer(source.samples * quiet, SR), "rms", target)
        stats = measure_stats(result)
        assert stats["rms_dbfs"] == pytest.approx(target, abs=0.5)
        assert stats["peak_dbfs"] <= -0.49


def test_limiter_does_not_touch_parts_that_are_quiet_enough():
    samples = tone(300, 2.0, 0.1).samples.copy()
    samples[SR : SR + 200] *= 9.9  # A single loud moment
    result = normalize_audio(AudioBuffer(samples, SR), "rms", -20.0).samples
    ratio = result[2000:18000] / np.where(np.abs(samples[2000:18000]) < 0.01, np.nan, samples[2000:18000])
    assert np.nanstd(ratio) < 1e-3


def test_peak_normalization():
    assert measure_stats(normalize_audio(tone(440, level=0.1), "peak", -1.0))["peak_dbfs"] == pytest.approx(-1.0, abs=0.05)


def test_trim_cut_and_join():
    clip = tone(440)
    assert trim_audio(clip, 200, 700).duration_sec == pytest.approx(0.5, abs=0.001)
    cut = cut_range(clip, 301, 612)
    assert cut.duration_sec == pytest.approx(0.689 - 0.005, abs=0.001)
    # No jump at the seam that is larger than the tone itself makes
    assert np.max(np.abs(np.diff(cut.samples[:, 0]))) < 1.5 * np.max(np.abs(np.diff(clip.samples[:, 0])))
    joined = join_audio(clip, tone(440, sr=48000, channels=2), 250)
    assert (joined.sample_rate, joined.channels) == (SR, 1)
    assert joined.duration_sec == pytest.approx(2.25, abs=0.001)
    assert not joined.samples[SR + 100 : SR + 5000].any()


@pytest.mark.parametrize("start,end", [(700, 700), (900, 100), (5000, 6000)])
def test_impossible_ranges_are_explained(start, end):
    for edit in (trim_audio, cut_range):
        with pytest.raises(AudioError) as err:
            edit(tone(440), start, end)
        assert err.value.code == "bad_range"
    with pytest.raises(AudioError) as err:
        cut_range(tone(440), 0, 1000)
    assert err.value.code == "nothing_left"


def test_waveform_and_channels():
    stereo = tone(440, channels=2)
    stereo.samples[:, 1] = 0
    assert max(compute_waveform_peaks(stereo, 100)) == pytest.approx(0.5, abs=0.01)  # Highest level, not the average
    assert len(compute_waveform_peaks(AudioBuffer(np.ones((5, 1), np.float32), SR), 100)) == 100
    assert convert_channels(stereo, 1).channels == 1


def test_all_effects_together():
    options = EffectOptions(80, 0.6, "rms", -16.0, 2, 48000)
    result = apply_effects(generate_demo_signal(), options)
    stats = measure_stats(result)
    assert (stats["sample_rate"], stats["channels"]) == (48000, 2)
    assert stats["rms_dbfs"] == pytest.approx(-16, abs=0.5)
