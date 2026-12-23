# Known limitations

- Windows voices need Windows. On Linux and macOS speech works only with Piper.
- There is no setting for emotion or emphasis, because the supported voices do not have one. Piper voices have no pitch setting, and of models with several speakers the first is used.
- Voices are not cloned. This is intentional.
- MP3 and all formats except WAV need an installed FFmpeg with `libmp3lame`.
- Noise reduction helps against steady noise (fan, hiss), not against music, voices or echo. Strong settings make speech sound dull.
- Loudness is measured as RMS and not as LUFS; platforms that ask for LUFS may show a different number.
- More than two channels are mixed to mono.
- Edits are lost when the page is closed; save the file before. The page asks.
- An audio file may have up to 300 MB and four hours. Long recordings need memory: filters on half an hour of stereo at 48 kHz used 1.3 to 2.3 GB in a test.

## Not tested

- A real microphone (the test uses the test microphone of the browser).
- Piper on an NVIDIA GPU. If Piper finds no suitable GPU, it silently uses the processor.
- macOS, the interface on Linux, Python versions other than 3.12 and 3.14, and browsers other than Microsoft Edge. GitHub Actions runs the automatic tests on Windows and Ubuntu with Python 3.12.
