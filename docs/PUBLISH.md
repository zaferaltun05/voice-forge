# Publishing notes

- **Repository:** [voice-forge](https://github.com/zaferaltun05/voice-forge)
- **Short description:** Local audio editor and voice-over studio: waveform editing, noise reduction, multi-speaker text to speech and batch conversion. No cloud.
- **Turkish description:** Yerel ses düzenleyici ve seslendirme stüdyosu: dalga formu düzenleme, gürültü azaltma, çok konuşmacılı seslendirme ve toplu dönüştürme. Bulut yok.
- **Topics:** `audio`, `audio-editor`, `text-to-speech`, `noise-reduction`, `dsp`, `numpy`, `python`, `piper`, `offline`, `turkish`
- **Technologies:** Python, NumPy, Web Audio API, JavaScript without framework, PowerShell/WinRT speech, FFmpeg (optional), pytest, Playwright

## Highlights

- Noise reduction, resampling and limiter written in NumPy, tested with signals
- Scripts with several speakers, pauses and paragraphs; finds the Turkish voice of Windows
- Undo without loss, progress and cancel for long jobs
- Local server that refuses requests from other web pages

## Portfolio text

VoiceForge edits recordings and turns scripts into voice-overs on your own computer. Its signal processing is written in NumPy, speech comes from the Windows voices or the open source program Piper, and the page is in Turkish and English. It was developed with AI coding agents under human direction.

## Summary for a job application

Local audio tool in Python: digital signal processing with NumPy, process control for speech engines, secure local HTTP API, accessible bilingual interface, automated tests including a real browser.

## Making a release

1. `python -m pytest`, `python scripts/package.py`, `python scripts/smoke_package.py`
2. Push to `main` and wait until the GitHub Actions run is green.
3. Create the tag and the release, and attach the ZIP and `SHA256SUMS.txt` from `releases/v<version>/`.
