# Publishing notes

- **Repository name:** `voiceforge`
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

VoiceForge edits recordings and turns scripts into voice-overs on the own computer. I wrote the signal processing in NumPy, connected the speech interface of Windows and the open source program Piper, and built a page in Turkish and English for both.

## Summary for a job application

Local audio tool in Python: digital signal processing with NumPy, process control for speech engines, secure local HTTP API, accessible bilingual interface, automated tests including a real browser.

## Before publishing

- Let the GitHub Actions workflow run once; it was not tested.
- Try a real microphone.
