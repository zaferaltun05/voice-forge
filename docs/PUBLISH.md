# VoiceForge — Publish & Portfolio Metadata

- **Repository Name:** `voiceforge`
- **Short Description (EN):** Offline audio DSP, STFT spectral noise reduction, loudness normalization, waveform editor, batch converter, and local TTS voiceover studio in Python.
- **Short Description (TR):** Spektral gürültü azaltma, ses normalizasyonu, dalga formu editörü, toplu dönüştürücü ve yerel TTS seslendirme sunan çevrimdışı Python ses stüdyosu.
- **GitHub Topics:** `audio-processing`, `dsp`, `noise-reduction`, `tts`, `python`, `numpy`, `waveform`, `local-first`, `open-source`
- **Technologies:** Python 3.11+, NumPy, Web Audio API, HTML5 Canvas, Windows SAPI, pytest, GitHub Actions

## Highlights
- Pure NumPy STFT spectral subtraction noise reduction and FFT high-pass rumble filter verified by SNR signal tests.
- Peak (`-1 dBFS`) and Podcast RMS (`-16 dBFS`) loudness normalization with soft-clipping brickwall limiter.
- Offline Windows SAPI TTS synthesis via injection-safe environment variables plus honest local Piper ONNX detection.
- Hardened `127.0.0.1` server with `Host`, `Origin`, and `Content-Type` CSRF/DNS-rebinding defenses.
