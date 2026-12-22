# Third-party notices

The package of VoiceForge contains no third-party code, voices or models.

| Software | Licence | Use |
|---|---|---|
| NumPy | BSD-3-Clause (and licences of bundled parts) | Needed; installed by the user or the start file from pypi.org |
| pytest, playwright-core | MIT, Apache-2.0 | Only for tests |

## Programs that are used if the user installed them

| Software | Licence | Use |
|---|---|---|
| FFmpeg | LGPL-2.1+ or GPL-2.0+, depending on the build | Started as a separate program for MP3 and other formats |
| Piper (`piper1-gpl` 1.3 and newer) | GPL-3.0 | Started as a separate program |
| Windows voices | Part of Windows; the Microsoft licence terms apply | Speech |

## Licences of Piper voices

The licence of a voice depends on the recordings it was trained with. Read its `MODEL_CARD`. As of 2026-12-23 in `rhasspy/piper-voices`:

| Voice | Recordings, according to the model card |
|---|---|
| `tr_TR-dfki-medium` (the only Turkish voice there) | CC BY-NC-SA 4.0: **not for commercial use** |
| `en_US-lessac-medium` | Own licence of the Blizzard Challenge 2013; read it before use |
| `en_US-ljspeech-medium`, `en_US-kristin-medium` | Public domain |
| `en_US-libritts_r-medium` | CC BY 4.0 |
