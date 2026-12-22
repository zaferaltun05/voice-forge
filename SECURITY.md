# Security Policy

- **Loopback Only:** Binds strictly to `127.0.0.1`.
- **DNS Rebinding & CSRF Defenses:** Validates `Host` and `Origin` headers on every request, requires `Content-Type: application/json` on `POST` endpoints (`415`), enforces a 30 MB body ceiling (`413`), and returns `400` on malformed JSON.
- **Injection-Safe Local TTS:** Windows SAPI synthesis passes script text exclusively through environment variables (`VF_TTS_TEXT`) to `powershell.exe -NoProfile -NonInteractive`, eliminating shell/script interpolation.
- **No Voice Cloning & Zero Cloud Uploads:** All audio stays on the user's machine.
