# Contributing to VoiceForge

1. `pip install -r requirements.txt pytest`, then `python -m pytest`. Tests that need Windows voices or FFmpeg are skipped if these are missing.
2. The page: `npm install --no-save playwright-core`, then `node scripts/ui-check.mjs` (needs Microsoft Edge).
3. Texts of the page belong into both `voiceforge/web/locales/en.json` and `tr.json`; a test compares them.
4. Audio code (`dsp.py`, `codecs.py`, `tts.py`, `script.py`) does not know about the web server.
5. No cloud services, no telemetry and no cloning of real people's voices.
6. Do not offer a setting that a voice does not support. Name the licence of a voice only if its model card states it.
