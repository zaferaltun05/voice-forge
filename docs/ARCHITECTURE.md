# Architecture

A Python program with a local web page. It needs only NumPy; there is no build step.

| File | Content |
|---|---|
| `voiceforge/dsp.py` | Editing, resampling, filters, noise reduction and levels on NumPy arrays |
| `voiceforge/codecs.py` | WAV reader and writer; other formats through FFmpeg |
| `voiceforge/script.py` | Notation of the scripts: paragraphs, `[Name]`, `[pause 800]` |
| `voiceforge/tts.py` | Windows voices, Piper and the folder with Piper voices |
| `voiceforge/store.py` | Recordings in a temporary folder; one background job at a time |
| `voiceforge/batch.py` | Several outputs in one ZIP, safe and unique file names |
| `voiceforge/server.py` | HTTP server, checks of callers and values |
| `voiceforge/web/` | Page without framework: `editor.js` (waveform), `app.js` (speech, batch), `common.js`, `recorder.js` (audio thread) |

## Decisions

- **Every edit makes a new clip.** The page only remembers ids; undo shows an older one. Clips are stored as 32-bit float, so repeated edits lose nothing. Above 3 GB the clips that were not used for the longest time are dropped.
- **Noise reduction** is spectral subtraction with 75 % overlap. The noise is estimated from the quietest 15 % of the frames; digital silence is ignored for this.
- **Resampling and rumble filter** work in the frequency domain on overlapping blocks. Half an hour of stereo at 48 kHz took about 10 seconds each on the test computer.
- **Loudness** is the average level (RMS) of the whole file, not LUFS. A limiter lowers only the loud moments to −0.5 dBFS.
- **Two sets of Windows voices.** `System.Speech` does not know the voices that Windows adds for other languages, for example the Turkish one. VoiceForge therefore uses `Windows.Media.SpeechSynthesis` and takes only voices from the older set that are missing there.
- **Text never becomes part of a command.** PowerShell reads the work from a JSON file, Piper from its standard input.
- **Errors have codes** which the page translates. A test checks that every code has a text.
