import struct

import numpy as np
import pytest

from voiceforge.codecs import encode, find_tool, read_audio_bytes, read_wav_bytes, write_wav_bytes
from voiceforge.dsp import AudioBuffer, AudioError, generate_demo_signal, measure_stats

needs_ffmpeg = pytest.mark.skipif(find_tool("ffmpeg") is None, reason="FFmpeg is not installed")


def wav(kind, bits, data, channels=1, rate=22050, extensible=False, before=b""):
    frame = channels * bits // 8
    fmt = struct.pack("<HHIIHH", 0xFFFE if extensible else kind, channels, rate, rate * frame, frame, bits)
    if extensible:
        fmt += struct.pack("<HHIH", 22, bits, 0, kind) + b"\x00\x00\x00\x00\x10\x00\x80\x00\x00\xaa\x00\x38\x9b\x71"
    body = b"WAVE" + before + b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(data)) + data
    return b"RIFF" + struct.pack("<I", len(body)) + body


@pytest.mark.parametrize("bits,error", [(16, 1 / 30000), (24, 1 / 8000000)])
def test_wav_round_trip(bits, error):
    source = generate_demo_signal()
    result = read_wav_bytes(write_wav_bytes(source, bits))
    assert result.sample_rate == source.sample_rate
    assert np.max(np.abs(result.samples - source.samples)) < error + 1e-7


@pytest.mark.parametrize("extensible", [False, True])
@pytest.mark.parametrize("kind,bits,dtype,scale", [(1, 16, "<i2", 32768), (1, 32, "<i4", 2**31), (3, 32, "<f4", 1), (3, 64, "<f8", 1)])
def test_reads_other_encodings(kind, bits, dtype, scale, extensible):
    values = np.array([0, 0.5, -0.5, 0.25]) * scale
    odd_chunk = b"LIST" + struct.pack("<I", 3) + b"abc\0"
    result = read_wav_bytes(wav(kind, bits, values.astype(dtype).tobytes(), 2, extensible=extensible, before=odd_chunk))
    assert result.samples.tolist() == [[0, 0.5], [-0.5, 0.25]]


def test_very_high_sample_rates_are_reduced():
    audio = read_wav_bytes(wav(1, 16, b"\0\x10" * 192000, rate=192000))
    assert audio.sample_rate == 48000 and audio.duration_sec == pytest.approx(1.0)


def test_reads_8_bit_and_a_recording_that_was_cut_off():
    assert read_wav_bytes(wav(1, 8, bytes([128, 255]))).samples[1, 0] == pytest.approx(0.99, abs=0.01)
    assert read_wav_bytes(write_wav_bytes(generate_demo_signal())[:-1001]).duration_sec == pytest.approx(1.977, abs=0.01)


@pytest.mark.parametrize("raw", [b"", b"RIFF", b"RIFF\0\0\0\0WAVE", b"x" * 500, wav(1, 16, b""), wav(1, 12, b"123456"), wav(1, 16, b"1234", channels=0)])
def test_unusable_wav_files(raw):
    with pytest.raises(AudioError) as err:
        read_wav_bytes(raw)
    assert err.value.code == "bad_audio"


@needs_ffmpeg
@pytest.mark.parametrize("rate", [16000, 22050, 48000, 96000])
def test_mp3_round_trip(rate):
    source = generate_demo_signal(rate, add_noise=False)
    mp3 = encode(source, "mp3", kbps=192)
    result = read_audio_bytes(mp3)
    assert result.duration_sec == pytest.approx(2.0, abs=0.12)
    assert measure_stats(result)["rms_dbfs"] == pytest.approx(measure_stats(source)["rms_dbfs"], abs=0.7)


@needs_ffmpeg
def test_ffmpeg_does_not_follow_playlists():
    for raw in (b"not audio at all" * 50, b"#EXTM3U\n#EXTINF:1,\nfile:///C:/Windows/Media/tada.wav\n", b"ffconcat version 1.0\nfile 'x.wav'\n"):
        with pytest.raises(AudioError) as err:
            read_audio_bytes(raw)
        assert err.value.code == "bad_audio"


def test_formats_without_ffmpeg_are_explained(monkeypatch):
    monkeypatch.setenv("PATH", "")
    for action in (lambda: encode(generate_demo_signal(), "mp3"), lambda: read_audio_bytes(b"ID3" + b"\0" * 100)):
        with pytest.raises(AudioError) as err:
            action()
        assert err.value.code == "ffmpeg_missing"


def test_tools_in_the_current_folder_are_not_used(monkeypatch, tmp_path):
    for name in ("ffmpeg.exe", "ffmpeg.cmd", "ffmpeg"):
        (tmp_path / name).write_bytes(b"MZ")
        (tmp_path / name).chmod(0o755)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", "")
    assert find_tool("ffmpeg") is None
