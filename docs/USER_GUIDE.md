# VoiceForge — User Guide

1. Start the local server: `python -m voiceforge.server` and open `http://127.0.0.1:47860`.
2. Load a `.wav` file, record directly from your microphone, or click **Load Noisy Demo Signal**.
3. Adjust **Spectral Noise Reduction**, **High-Pass Rumble Filter**, **Loudness Normalization**, and **Trim Start/End**, then click **Apply DSP & Update Waveform**.
4. Use **Local TTS Studio** to synthesize text offline using your installed Windows SAPI voices and send the audio directly to the waveform editor.
5. Use **Batch Converter** to process multiple `.wav` files into a single mastered ZIP archive.
