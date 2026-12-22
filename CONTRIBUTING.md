# Contributing to VoiceForge

1. Keep DSP and TTS logic in `voiceforge/` strictly decoupled from `voiceforge/web/`.
2. Maintain 100% key parity between `voiceforge/web/locales/en.json` and `tr.json`.
3. Never introduce cloud TTS APIs, telemetry, or unauthorized voice cloning.
4. Run `python -m pytest -v` before opening a pull request.
