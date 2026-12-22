from __future__ import annotations

import base64
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from . import __version__
from .batch import BatchAudioOptions, process_batch_wavs
from .dsp import (
    compute_waveform_peaks,
    convert_channels,
    cut_range,
    generate_demo_voice_signal,
    highpass_filter,
    measure_stats,
    normalize_audio,
    read_wav_bytes,
    resample_audio,
    spectral_denoise,
    trim_audio,
    write_wav_bytes,
)
from .tts import get_tts_status, synthesize_windows_sapi_wav

WEB_DIR = Path(__file__).resolve().parent / "web"
ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
MAX_BODY_BYTES = 30 * 1024 * 1024  # 30 MB


def _decode_wav_b64(data_str: str | None) -> bytes:
    if not data_str:
        return write_wav_bytes(generate_demo_voice_signal(22050, 2.0, add_noise=True))
    raw_b64 = data_str.split(",", 1)[1] if "," in data_str else data_str
    return base64.b64decode(raw_b64)


class VoiceForgeServer(ThreadingHTTPServer):
    allowed_hosts: set[str]
    allowed_origins: set[str]


class VoiceForgeHandler(BaseHTTPRequestHandler):
    server: VoiceForgeServer

    def log_message(self, format: str, *args: Any) -> None:
        if os.environ.get("VOICEFORGE_QUIET") != "1":
            super().log_message(format, *args)

    def _check_security(self, require_json: bool = False) -> bool:
        host = (self.headers.get("Host") or "").strip().lower()
        if host and host not in self.server.allowed_hosts:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Forbidden Host header."})
            return False

        origin = (self.headers.get("Origin") or "").strip().lower()
        if origin and origin not in self.server.allowed_origins:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Forbidden Origin header."})
            return False

        if require_json:
            ctype = (self.headers.get("Content-Type") or "").lower()
            if not ctype.startswith("application/json"):
                self._send_json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Content-Type must be application/json."})
                return False
        return True

    def _send_json(self, status: int, data: Any) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, status: int, content_type: str, data: bytes, filename: str | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self) -> tuple[dict[str, Any] | None, int | None, str | None]:
        length = int(self.headers.get("Content-Length", "0"))
        if length > MAX_BODY_BYTES:
            return None, HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Request body exceeds 30 MB limit."
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            parsed = json.loads(raw.decode("utf-8"))
            if not isinstance(parsed, dict):
                return None, HTTPStatus.BAD_REQUEST, "Expected JSON object."
            return parsed, None, None
        except Exception:
            return None, HTTPStatus.BAD_REQUEST, "Malformed JSON payload."

    def do_GET(self) -> None:
        if not self._check_security(require_json=False):
            return
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/meta":
            self._send_json(
                HTTPStatus.OK,
                {
                    "version": __version__,
                    "tts": get_tts_status(),
                },
            )
            return

        if path == "/api/demo":
            audio = generate_demo_voice_signal(22050, 2.0, add_noise=True)
            wav_bytes = write_wav_bytes(audio, bit_depth=16)
            self._send_json(
                HTTPStatus.OK,
                {
                    "wav_b64": "data:audio/wav;base64," + base64.b64encode(wav_bytes).decode("ascii"),
                    "stats": measure_stats(audio),
                    "peaks": compute_waveform_peaks(audio, 220),
                },
            )
            return

        if path in ("/logo.svg", "/icon.svg"):
            asset_file = ASSETS_DIR / path.lstrip("/")
            if asset_file.exists():
                self._send_bytes(HTTPStatus.OK, "image/svg+xml", asset_file.read_bytes())
                return

        rel = "index.html" if path == "/" else path.lstrip("/")
        web_root = str(WEB_DIR.resolve()) + os.sep
        candidate = (WEB_DIR / rel).resolve()
        if str(candidate).startswith(web_root) and candidate.is_file():
            ctype, _ = mimetypes.guess_type(str(candidate))
            self._send_bytes(HTTPStatus.OK, ctype or "application/octet-stream", candidate.read_bytes())
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:
        if not self._check_security(require_json=True):
            return
        payload, err_status, err_msg = self._read_json()
        if err_status is not None or payload is None:
            self._send_json(err_status or HTTPStatus.BAD_REQUEST, {"error": err_msg or "Bad request"})
            return

        parsed = urlparse(self.path)
        path = parsed.path

        try:
            if path == "/api/process":
                wav_bytes = _decode_wav_b64(payload.get("wav_b64"))
                audio = read_wav_bytes(wav_bytes)

                trim_start = payload.get("trim_start_ms")
                trim_end = payload.get("trim_end_ms")
                if trim_start is not None or trim_end is not None:
                    audio = trim_audio(
                        audio,
                        float(trim_start or 0.0),
                        float(trim_end) if trim_end is not None and float(trim_end) > 0 else None,
                    )

                cut_start = payload.get("cut_start_ms")
                cut_end = payload.get("cut_end_ms")
                if cut_start is not None and cut_end is not None and float(cut_end) > float(cut_start):
                    audio = cut_range(audio, float(cut_start), float(cut_end))

                hp_hz = float(payload.get("highpass_hz", 0.0))
                if hp_hz > 0:
                    audio = highpass_filter(audio, hp_hz)

                denoise = float(payload.get("denoise_strength", 0.0))
                if denoise > 0:
                    audio = spectral_denoise(audio, denoise)

                norm_mode = str(payload.get("normalize_mode", "none"))
                if norm_mode in ("peak", "rms"):
                    audio = normalize_audio(audio, mode=norm_mode, target_dbfs=float(payload.get("target_dbfs", -1.0)))

                target_ch = payload.get("target_channels")
                if target_ch in (1, 2):
                    audio = convert_channels(audio, int(target_ch))

                target_sr = payload.get("target_sample_rate")
                if target_sr:
                    audio = resample_audio(audio, int(target_sr))

                bit_depth = int(payload.get("bit_depth", 16))
                out_bytes = write_wav_bytes(audio, bit_depth=bit_depth)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "wav_b64": "data:audio/wav;base64," + base64.b64encode(out_bytes).decode("ascii"),
                        "stats": measure_stats(audio),
                        "peaks": compute_waveform_peaks(audio, 220),
                    },
                )
                return

            if path == "/api/tts/synthesize":
                text = str(payload.get("text", ""))
                voice = payload.get("voice")
                rate = int(payload.get("rate", 0))
                wav_bytes = synthesize_windows_sapi_wav(text, str(voice) if voice else None, rate=rate)
                audio = read_wav_bytes(wav_bytes)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "wav_b64": "data:audio/wav;base64," + base64.b64encode(wav_bytes).decode("ascii"),
                        "stats": measure_stats(audio),
                        "peaks": compute_waveform_peaks(audio, 220),
                    },
                )
                return

            if path == "/api/batch":
                raw_files = payload.get("files") or []
                files: list[tuple[str, bytes]] = []
                if not raw_files:
                    files.append(("demo_voice.wav", write_wav_bytes(generate_demo_voice_signal(22050, 1.5, True))))
                else:
                    for i, item in enumerate(raw_files):
                        name = str(item.get("name") or f"clip_{i + 1}.wav")
                        files.append((name, _decode_wav_b64(item.get("wav_b64"))))

                opts = BatchAudioOptions(
                    denoise_strength=float(payload.get("denoise_strength", 0.65)),
                    highpass_hz=float(payload.get("highpass_hz", 80.0)),
                    normalize_mode=str(payload.get("normalize_mode", "rms")),
                    target_dbfs=float(payload.get("target_dbfs", -16.0)),
                    target_sample_rate=int(payload["target_sample_rate"]) if payload.get("target_sample_rate") else None,
                    target_channels=int(payload["target_channels"]) if payload.get("target_channels") in (1, 2) else None,
                    bit_depth=int(payload.get("bit_depth", 16)),
                )
                summary, zip_bytes = process_batch_wavs(files, opts)
                if zip_bytes is None:
                    raise RuntimeError("Failed to generate batch ZIP.")
                self._send_bytes(
                    HTTPStatus.OK,
                    "application/zip",
                    zip_bytes,
                    filename=f"voiceforge-batch-{summary.completed}-files.zip",
                )
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found."})
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})


def create_server(host: str = "127.0.0.1", port: int = 47860) -> VoiceForgeServer:
    srv = VoiceForgeServer((host, port), VoiceForgeHandler)
    actual_port = srv.server_address[1]
    srv.allowed_hosts = {f"127.0.0.1:{actual_port}", f"localhost:{actual_port}"}
    srv.allowed_origins = {f"http://127.0.0.1:{actual_port}", f"http://localhost:{actual_port}"}
    return srv


def main() -> None:
    host = os.environ.get("VOICEFORGE_HOST", "127.0.0.1")
    port = int(os.environ.get("VOICEFORGE_PORT", "47860"))
    server = create_server(host, port)
    print(f"VoiceForge Studio running at http://{host}:{server.server_address[1]}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
