# VoiceForge

<p align="center">
  <img src="assets/logo.svg" alt="VoiceForge Logo" width="120" height="120" />
</p>

**VoiceForge** is a 100% offline audio DSP, waveform editing, batch conversion, and local TTS voiceover studio powered by Python (**NumPy** + stdlib `wave`) and an **Acoustic Mastering Console** web UI. Zero cloud APIs, zero per-character fees, and zero unauthorized voice cloning.

- **Turkish documentation:** [README.tr.md](README.tr.md)
- **User Guide:** [docs/USER_GUIDE.md](docs/USER_GUIDE.md)
- **Architecture:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **Security Policy:** [SECURITY.md](SECURITY.md)

## Features

- **Waveform Visualization & Recording:** Interactive HTML5 Canvas peak waveform viewer, browser microphone recording to PCM WAV, trim/cut editing, and live audio playback.
- **Spectral Noise Reduction & High-Pass Filter:** Real STFT spectral subtraction (Hann-windowed 50% overlap-add in NumPy) plus zero-phase 80 Hz high-pass rumble removal.
- **Loudness Normalization:** Peak (`-1.0 dBFS`) and Podcast RMS (`-16.0 dBFS`) normalization with a `-0.5 dBFS` soft-clipping brickwall limiter.
- **Free Offline Local TTS:** Synthesize scripts locally using installed Windows SAPI (`System.Speech`) voices (zero internet) plus honest detection for optional local Piper ONNX CLI.
- **Batch Audio Converter:** Apply noise reduction, high-pass filtering, normalization, channel conversion (Mono/Stereo), resampling (`16–48 kHz`), and 16/24-bit PCM WAV export across multiple files into one ZIP archive.
- **Hardened Local Server (`127.0.0.1`):** Strict `Host`, `Origin`, and `Content-Type: application/json` enforcement blocking DNS rebinding and cross-site requests.
- **Bilingual & Dual Theme:** Complete **English** and **Turkish** UI (100% key parity test) and **Dark** / **Light** themes.

## Screenshots

| Waveform & DSP Console (Dark · EN) | Waveform & DSP Console (Light · TR) |
|---|---|
| ![VoiceForge Dark EN](docs/screenshots/studio-dark-en.png) | ![VoiceForge Light TR](docs/screenshots/studio-light-tr.png) |

## Quick Start

```bash
pip install -r requirements.txt
python -m voiceforge.server
```
Open `http://127.0.0.1:47860` in your browser.

### Run Tests & Build Package
```bash
python -m pytest -v
python scripts/package.py
```

## License

MIT — see [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
