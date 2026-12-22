# User guide

Start `start-voiceforge.cmd` (Windows) or run `python -m voiceforge.server --open`. The page is at `http://127.0.0.1:47860`; `--port` chooses another port. Close the program window or press Ctrl+C to stop.

## Edit a recording

1. **Open audio file**, **Record from microphone**, or try the noisy test tone.
2. Drag over the waveform to select a part, or type **From** and **To** in seconds. Click the waveform to move the playback position.
3. **Keep only selection** or **Delete selection**. **Append audio file…** adds a second file at the end, after the chosen pause.
4. **Improve sound**: noise, rumble below a frequency, loudness. Listen after **Apply**; **Undo** brings the previous sound back.
5. Enter a name, choose the format and press **Save file**.

## Voice-over

Write or paste the text. The notation:

```text
[Host] Welcome to our show. [pause 400] Today we talk about walks.

[Guest] Thank you for having me!
```

- An empty line starts a new paragraph; the pause between paragraphs can be set.
- `[Name]` at the start of a line changes the speaker until the next name. Every speaker gets own settings for voice, speed and pitch.
- `[pause 400]` or `[duraklama 400]` waits that many milliseconds (at most 10,000).

**Speak and open in editor** creates one recording. **Speak and save ZIP** creates one file per text file or per paragraph.

### More voices

- **Windows:** Settings › Time & language › Speech › Add voices. Then press **Search again**. For Turkish this adds *Microsoft Tolga*.
- **Piper** is a separate program (`pip install piper-tts`). When it is on `PATH`, add a voice with its two files `.onnx` and `.onnx.json`, for example from `rhasspy/piper-voices` on Hugging Face. **Check the licence first:** the only Turkish voice there may not be used commercially. See `THIRD_PARTY_NOTICES.md`.

## Many files

Choose the files, noise, loudness, sample rate, channels and format. A file that cannot be read is listed and does not stop the others. Files with the same name are numbered.

## FFmpeg

With FFmpeg on `PATH`, VoiceForge also opens MP3, FLAC, OGG and M4A, and saves MP3. For example: `winget install Gyan.FFmpeg`. Restart VoiceForge afterwards.
