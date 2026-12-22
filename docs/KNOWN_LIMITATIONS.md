# VoiceForge — Known Limitations

1. **WAV Native Codec:** Built-in zero-dependency codec supports 8/16/24/32-bit PCM WAV input and 16/24-bit PCM WAV output. MP3/FLAC require external FFmpeg conversion outside VoiceForge.
2. **Windows SAPI TTS:** Built-in offline TTS uses Windows `System.Speech` and therefore depends on voices installed in Windows Settings. On Linux/macOS, SAPI is reported as `unavailable`.
3. **Optional Piper ONNX:** Piper VITS models are not bundled inside the portable zip; users can install `piper` locally to enable them.
4. **Microphone Recording:** Browser microphone recording requires a connected capture device and browser permission; not tested against physical microphone hardware in CI.
