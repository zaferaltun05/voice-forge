# Security

VoiceForge is a program for one person on one computer.

- The server listens on `127.0.0.1` only. This cannot be changed by a setting.
- Every request must carry the right `Host`; requests with a foreign `Origin` are refused. So other web pages cannot use the program.
- `POST` needs `application/json` or `application/octet-stream`. JSON is limited to 2 MB, an audio file to 300 MB, a voice model to 400 MB.
- The text to speak is handed to PowerShell and Piper in a file, never as part of a command.
- FFmpeg is only allowed to open local files in listed audio formats, so a playlist inside an upload cannot load anything else. Programs in the current folder are not used, only those on `PATH`.
- Recordings stay in a temporary folder and are deleted when the program ends normally. After a crash the folder `voiceforge-…` can remain in the temporary folder of the system.
- Piper voices are stored in `%LOCALAPPDATA%\VoiceForge\models` (or `VOICEFORGE_DATA_DIR`). Add only models from sources you trust.
- The program makes no internet connections. `start-voiceforge.cmd` downloads NumPy once, after asking.

Please report problems privately through the security tab of the repository.
