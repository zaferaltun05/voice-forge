# VoiceForge

<p align="center"><img src="voiceforge/web/logo.svg" alt="VoiceForge logo" width="112" height="112" /></p>

An audio editor and voice-over studio on your own computer. It cuts and cleans recordings, reads scripts with several speakers and converts many files at once. No cloud service is involved. [Türkçe](README.tr.md)

![Audio editor](docs/screenshots/editor-dark-en.png)

## Features

- **Editor:** open or record, select on the waveform, trim, delete, append files, undo
- **Better sound:** steady noise, rumble filter, peak or average loudness without clipping
- **Voice-over:** Windows voices (also Turkish) and optionally Piper voices; own voice, speed and pitch for every speaker; paragraphs and pauses
- **Many files:** one audio file per text or paragraph, conversion of many recordings, progress and cancel
- **Formats:** WAV with 16 or 24 bit; with an installed FFmpeg also MP3 output and MP3, FLAC, OGG and M4A input
- English and Turkish, light and dark theme

![Voice-over](docs/screenshots/voice-dark-en.png)

## Start

**Download:** the portable ZIP and its `SHA256SUMS.txt` are on the [releases page](https://github.com/zaferaltun05/voice-forge/releases/latest).

Python 3.11 or newer is needed.

- **Windows:** open `start-voiceforge.cmd`. If NumPy is missing, it asks before downloading it.
- **Others:** `pip install -r requirements.txt`, then `python -m voiceforge.server --open`

## Development

```bash
pip install -r requirements.txt pytest
python -m pytest
python scripts/package.py
```

## How it was made

VoiceForge was developed with AI coding agents (Claude Code and Antigravity) under human direction. The review notes are in [docs/REVIEW.md](docs/REVIEW.md).

## Documentation

[User guide](docs/USER_GUIDE.md) · [Architecture](docs/ARCHITECTURE.md) · [Known limitations](docs/KNOWN_LIMITATIONS.md) · [Security](SECURITY.md) · [Third-party notices](THIRD_PARTY_NOTICES.md) · [Changelog](CHANGELOG.md)

Licence: [MIT](LICENSE). Piper voices have their own licences; some may not be used commercially.
