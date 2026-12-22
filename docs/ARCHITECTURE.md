# VoiceForge — System Architecture

- `voiceforge/dsp.py`: Pure NumPy + stdlib `wave` audio engine (16/24-bit PCM WAV codec, STFT Hann-windowed spectral subtraction noise reduction, FFT Butterworth-like high-pass filter, Peak & RMS normalization with soft-clipping guard, trim/cut/channel/resampling, peak envelope mipmaps).
- `voiceforge/tts.py`: Offline Windows SAPI (`System.Speech`) voice enumerator and environment-variable-safe WAV synthesizer, plus honest detection of optional external Piper ONNX CLI.
- `voiceforge/batch.py`: Non-destructive batch WAV processor producing ZIP archives or collision-safe output folders.
- `voiceforge/server.py`: Hardened `127.0.0.1` `ThreadingHTTPServer` enforcing `Host`, `Origin`, `Content-Type`, body size limits, and static root containment.
- `voiceforge/web/`: Zero-build Acoustic Mastering Console UI (HTML5 Canvas waveform, Web Audio microphone recorder, EN/TR, Dark/Light).
