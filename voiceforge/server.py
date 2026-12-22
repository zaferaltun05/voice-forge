"""The local web server: checks who is asking, reads the input and calls the audio code."""
from __future__ import annotations

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
import threading
import traceback
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlsplit
import webbrowser

from . import __version__
from .batch import OutputOptions, read_file, safe_stem, write_zip
from .codecs import encode, find_tool, read_audio_bytes
from .dsp import (
    AudioBuffer,
    AudioError,
    EffectOptions,
    apply_effects,
    compute_waveform_peaks,
    cut_range,
    generate_demo_signal,
    join_audio,
    measure_stats,
    trim_audio,
)
from .script import Speech, parse_script, split_paragraphs
from .store import FileStore, JobControl, JobManager
from .tts import MAX_MODEL_BYTES, ModelFolder, VoiceCatalog, VoiceSettings, default_data_dir, speak

WEB_DIR = Path(__file__).resolve().parent / "web"
MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_UPLOAD_BYTES = 300 * 1024 * 1024
MAX_DISCARD_BYTES = 512 * 1024 * 1024
MAX_BATCH_ITEMS = 200
MAX_EDIT_MS = 24 * 3600 * 1000
PEAK_BINS = 900
LOOPBACK_HOSTS = ("127.0.0.1", "localhost")
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
}
CSP = "default-src 'self'; media-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _invalid(message: str) -> ApiError:
    return ApiError(HTTPStatus.BAD_REQUEST, "invalid_request", message)


# --- Reading values -------------------------------------------------------------------------------


def _number(data: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    value = data.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise _invalid(f"'{key}' must be a number.")
    if not low <= value <= high:
        raise _invalid(f"'{key}' must be between {low} and {high}.")
    return value


def _choice(data: dict[str, Any], key: str, default: Any, allowed: tuple) -> Any:
    value = data.get(key, default)
    if value not in allowed or isinstance(value, bool) != isinstance(allowed[0], bool):
        raise _invalid(f"'{key}' must be one of {', '.join(map(str, allowed))}.")
    return value


def _text(data: dict[str, Any], key: str, limit: int) -> str:
    value = data.get(key, "")
    if not isinstance(value, str) or len(value) > limit:
        raise _invalid(f"'{key}' must be a text of at most {limit} characters.")
    return value


def _items(data: dict[str, Any], key: str) -> list[dict[str, Any]]:
    value = data.get(key)
    if not isinstance(value, list) or not value or not all(isinstance(x, dict) for x in value):
        raise _invalid(f"'{key}' must be a list with at least one entry.")
    if len(value) > MAX_BATCH_ITEMS:
        raise ApiError(HTTPStatus.BAD_REQUEST, "too_many", f"At most {MAX_BATCH_ITEMS} files are possible at once.")
    return value


def _effects(data: dict[str, Any]) -> EffectOptions:
    return EffectOptions(
        highpass_hz=_number(data, "highpass_hz", 0, 0, 500),
        denoise_strength=_number(data, "denoise_strength", 0, 0, 1),
        normalize_mode=_choice(data, "normalize_mode", "none", ("none", "peak", "rms")),
        target_dbfs=_number(data, "target_dbfs", -1.0, -60, 0),
        target_channels=_choice(data, "target_channels", None, (None, 1, 2)),
        target_sample_rate=_choice(data, "target_sample_rate", None, (None, 16000, 22050, 24000, 44100, 48000)),
    )


def _output(data: dict[str, Any]) -> OutputOptions:
    fmt = _choice(data, "format", "wav", ("wav", "mp3"))
    if fmt == "mp3" and find_tool("ffmpeg") is None:
        raise AudioError("ffmpeg_missing", "MP3 needs FFmpeg, which is not installed.")
    effects = data.get("effects", {})
    if not isinstance(effects, dict):
        raise _invalid("'effects' must be an object.")
    return OutputOptions(
        format=fmt,
        bit_depth=_choice(data, "bit_depth", 16, (16, 24)),
        kbps=_choice(data, "kbps", 192, (96, 128, 192, 256, 320)),
        effects=_effects(effects),
    )


def _voices(data: dict[str, Any]) -> dict[str, VoiceSettings]:
    raw = data.get("voices")
    if not isinstance(raw, dict) or "" not in raw or not all(isinstance(v, dict) for v in raw.values()):
        raise _invalid("'voices' must name a voice for each speaker, and one under the empty name.")
    return {
        speaker: VoiceSettings(
            voice=_text(v, "voice", 200),
            rate=_number(v, "rate", 1.0, 0.5, 2.0),
            pitch=round(_number(v, "pitch", 0, -50, 50)),
        )
        for speaker, v in raw.items()
    }


# --- Server ---------------------------------------------------------------------------------------


class VoiceForgeServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows this option would let a second program share the port instead of reporting it as taken.
    allow_reuse_address = os.name != "nt"

    def __init__(self, address: tuple[str, int], data_dir: Path | None = None) -> None:
        super().__init__(address, VoiceForgeHandler)
        self.models = ModelFolder((data_dir or default_data_dir()) / "models")
        self.voices = VoiceCatalog(self.models)
        self.store = FileStore()
        self.jobs = JobManager(self.store.folder)
        self.edit_gate = threading.Lock()  # One edit at a time bounds the memory that long recordings need

    def server_close(self) -> None:
        super().server_close()
        if hasattr(self, "jobs"):  # Missing if the port could not be opened
            self.jobs.close()
            self.store.close()


class VoiceForgeHandler(BaseHTTPRequestHandler):
    server: VoiceForgeServer
    server_version = "VoiceForge"
    sys_version = ""
    timeout = 60

    def log_message(self, format: str, *args: Any) -> None:
        if os.environ.get("VOICEFORGE_QUIET") != "1":
            super().log_message(format, *args)

    # --- plumbing ---------------------------------------------------------------------------------

    def _headers(self, status: int, content_type: str, length: int, filename: str | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", CSP)
        if filename:
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(filename)}")
        self.end_headers()

    def _send_bytes(self, status: int, content_type: str, data: bytes, filename: str | None = None) -> None:
        self._headers(status, content_type, len(data), filename)
        self.wfile.write(data)

    def _send_json(self, status: int, data: Any) -> None:
        self._send_bytes(status, CONTENT_TYPES[".json"], json.dumps(data).encode("utf-8"))

    def _check_caller(self) -> None:
        """Any web page can send requests to this computer; only our own page may be answered."""
        host = self.headers.get("Host", "")
        try:
            parts = urlsplit(f"//{host}")
            trusted = parts.hostname in LOOPBACK_HOSTS and (parts.port or 80) == self.server.server_address[1]
        except ValueError:
            trusted = False
        origin = self.headers.get("Origin")
        if not trusted or (origin is not None and origin != f"http://{host}"):
            raise ApiError(HTTPStatus.FORBIDDEN, "forbidden", "Requests from other sites are not accepted.")

    def _body_length(self, limit: int, content_type: str) -> int:
        if self.headers.get_content_type() != content_type:
            raise ApiError(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "invalid_request", f"Send the data as {content_type}.")
        text = self.headers.get("Content-Length", "")
        if not (text.isascii() and text.isdigit()):
            raise ApiError(HTTPStatus.LENGTH_REQUIRED, "invalid_request", "Content-Length is missing.")
        length = int(text)
        if length > limit:
            message = f"The file is larger than {limit // (1024 * 1024)} MB."
            raise ApiError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "too_large", message)
        return length

    def _read(self, size: int) -> bytes:
        chunk = self.rfile.read(size)
        self._body_read += len(chunk)
        return chunk

    def _read_body(self, limit: int, content_type: str) -> bytes:
        length = self._body_length(limit, content_type)
        data = self._read(length)
        if len(data) != length:
            raise ConnectionError("The request ended early.")
        return data

    def _read_json(self) -> dict[str, Any]:
        try:
            payload = json.loads(self._read_body(MAX_JSON_BYTES, "application/json").decode("utf-8"))
        except (ValueError, RecursionError) as exc:
            raise _invalid("The request is not valid JSON.") from exc
        if not isinstance(payload, dict):
            raise _invalid("The request must be a JSON object.")
        return payload

    def _send_error(self, status: int, code: str, message: str) -> None:
        text = self.headers.get("Content-Length", "")
        if text.isascii() and text.isdigit():
            # Answering while the browser still sends would break the connection, so the rest is dropped first.
            rest = min(int(text), MAX_DISCARD_BYTES) - self._body_read
            while rest > 0 and (chunk := self.rfile.read(min(rest, 1024 * 1024))):
                rest -= len(chunk)
        self._send_json(status, {"error": code, "message": message})

    def _handle(self, method: str) -> None:
        self._body_read = 0
        try:
            try:
                self._check_caller()
                try:
                    url = urlsplit(self.path)
                except ValueError as exc:
                    raise _invalid("The address is not valid.") from exc
                self.query = {key: values[0] for key, values in parse_qs(url.query).items()}
                self._route(method, unquote(url.path))
            except ApiError as exc:
                self._send_error(exc.status, exc.code, exc.message)
            except AudioError as exc:
                status = HTTPStatus.CONFLICT if exc.code == "busy" else HTTPStatus.BAD_REQUEST
                self._send_error(status, exc.code, str(exc))
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except Exception:
            traceback.print_exc()
            self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, "internal", "Internal error.")

    def do_GET(self) -> None:
        self._handle("GET")

    def do_POST(self) -> None:
        self._handle("POST")

    def do_DELETE(self) -> None:
        self._handle("DELETE")

    # --- routes -----------------------------------------------------------------------------------

    def _route(self, method: str, path: str) -> None:
        if not path.startswith("/api/"):
            if method == "GET":
                return self._static(path)
            raise ApiError(HTTPStatus.NOT_FOUND, "not_found", "Not found.")
        fixed = {
            ("GET", "/api/meta"): self._meta,
            ("POST", "/api/clips"): self._clip_add,
            ("POST", "/api/clips/demo"): self._clip_demo,
            ("POST", "/api/uploads"): self._upload,
            ("POST", "/api/script"): self._script,
            ("POST", "/api/speech"): self._speech,
            ("POST", "/api/batch"): self._batch,
            ("POST", "/api/models"): self._model_add,
        }
        if (method, path) in fixed:
            return fixed[method, path]()
        patterns = (
            ("GET", r"/api/clips/([0-9a-f]+)/audio", self._clip_audio),
            ("POST", r"/api/clips/([0-9a-f]+)/edit", self._clip_edit),
            ("GET", r"/api/jobs/([0-9a-f]+)", self._job_state),
            ("POST", r"/api/jobs/([0-9a-f]+)/cancel", self._job_cancel),
            ("GET", r"/api/jobs/([0-9a-f]+)/download", self._job_download),
            ("DELETE", r"/api/models/([^/]+)", self._model_delete),
        )
        for verb, pattern, action in patterns:
            match = re.fullmatch(pattern, path)
            if verb == method and match:
                try:
                    return action(match.group(1))
                except KeyError as exc:
                    raise ApiError(HTTPStatus.NOT_FOUND, "not_found", "Not found.") from exc
        raise ApiError(HTTPStatus.NOT_FOUND, "not_found", "Not found.")

    def _static(self, path: str) -> None:
        rel = "index.html" if path == "/" else path.lstrip("/")
        try:
            candidate = (WEB_DIR / rel).resolve()
            found = candidate.is_relative_to(WEB_DIR) and candidate.is_file()
        except (OSError, ValueError):  # For example a null character in the name
            found = False
        if not found or candidate.suffix not in CONTENT_TYPES:
            raise ApiError(HTTPStatus.NOT_FOUND, "not_found", "Not found.")
        self._send_bytes(HTTPStatus.OK, CONTENT_TYPES[candidate.suffix], candidate.read_bytes())

    def _meta(self) -> None:
        self._send_json(
            HTTPStatus.OK,
            {
                "version": __version__,
                # Only whether the tools exist; their paths would tell the name of the user
                "tools": {"ffmpeg": find_tool("ffmpeg") is not None, "piper": find_tool("piper") is not None},
                "voices": self.server.voices.list(refresh=self.query.get("refresh") == "1"),
                "models": self.server.models.list(),
                "limits": {"uploadBytes": MAX_UPLOAD_BYTES, "modelBytes": MAX_MODEL_BYTES, "items": MAX_BATCH_ITEMS},
            },
        )

    # --- recordings -------------------------------------------------------------------------------

    def _clip(self, clip_id: Any) -> AudioBuffer:
        try:
            return self.server.store.clip(str(clip_id))
        except KeyError as exc:
            raise ApiError(HTTPStatus.GONE, "clip_missing", "This recording is no longer available.") from exc

    def _describe(self, audio: AudioBuffer) -> dict[str, Any]:
        clip_id = self.server.store.add_clip(audio)
        return {"id": clip_id, "stats": measure_stats(audio), "peaks": compute_waveform_peaks(audio, PEAK_BINS)}

    def _clip_add(self) -> None:
        data = self._read_body(MAX_UPLOAD_BYTES, "application/octet-stream")
        with self.server.edit_gate:
            result = self._describe(read_audio_bytes(data))
        self._send_json(HTTPStatus.CREATED, result)

    def _clip_demo(self) -> None:
        self._read_json()
        self._send_json(HTTPStatus.CREATED, self._describe(generate_demo_signal()))

    def _clip_edit(self, clip_id: str) -> None:
        data = self._read_json()
        operation = _choice(data, "op", "", ("trim", "cut", "join", "effects"))
        with self.server.edit_gate:
            audio = self._clip(clip_id)
            if operation == "join":
                audio = join_audio(audio, self._clip(data.get("other")), _number(data, "gap_ms", 0, 0, 60_000))
            elif operation == "effects":
                audio = apply_effects(audio, _effects(data))
            else:
                start = _number(data, "start_ms", 0, 0, MAX_EDIT_MS)
                end = _number(data, "end_ms", 0, 0, MAX_EDIT_MS)
                audio = (trim_audio if operation == "trim" else cut_range)(audio, start, end)
            result = self._describe(audio)
        self._send_json(HTTPStatus.CREATED, result)

    def _clip_audio(self, clip_id: str) -> None:
        kbps = self.query.get("kbps", "192")
        options = _output(
            {
                "format": self.query.get("format", "wav"),
                "bit_depth": 24 if self.query.get("bits") == "24" else 16,
                "kbps": int(kbps) if re.fullmatch(r"[0-9]{1,4}", kbps) else 0,
            }
        )
        data = encode(self._clip(clip_id), options.format, options.bit_depth, options.kbps)
        name = self.query.get("name")
        filename = f"{safe_stem(name)}.{options.format}" if name else None
        self._send_bytes(HTTPStatus.OK, "audio/mpeg" if options.format == "mp3" else "audio/wav", data, filename)

    def _upload(self) -> None:
        data = self._read_body(MAX_UPLOAD_BYTES, "application/octet-stream")
        self._send_json(HTTPStatus.CREATED, {"id": self.server.store.add_upload(data)})

    # --- speech and batch -------------------------------------------------------------------------

    def _script(self) -> None:
        """Tell the page which speakers a script has, so that it can offer a voice for each."""
        parts = parse_script(_text(self._read_json(), "text", 1_000_000))
        speakers = list(dict.fromkeys(p.speaker for p in parts if isinstance(p, Speech)))
        self._send_json(HTTPStatus.OK, {"speakers": speakers, "paragraphs": len(split_paragraphs(parts))})

    def _speech(self) -> None:
        data = self._read_json()
        voices = _voices(data)
        pause = round(_number(data, "paragraph_pause_ms", 500, 0, 10_000))
        gpu = _choice(data, "gpu", False, (False, True))
        to_zip = _choice(data, "target", "clip", ("clip", "zip")) == "zip"
        options = _output(data)
        scripts = [
            (_text(item, "name", 200) or "speech", parse_script(_text(item, "text", 1_000_000)))
            for item in _items(data, "items")
        ]
        if len(scripts) > 1 and not to_zip:
            raise _invalid("Several scripts can only be written into a ZIP.")
        if _choice(data, "split", False, (False, True)):  # One file for each paragraph
            scripts = [
                (f"{safe_stem(name)}-{number:03d}", group)
                for name, parts in scripts
                for number, group in enumerate(split_paragraphs(parts), 1)
            ]
        catalog = self.server.voices
        for settings in voices.values():
            if not catalog.has(settings.voice):
                raise AudioError("voice_missing", "This voice is not installed.")

        def make(parts: list, control: JobControl, on_piece: Any = lambda: None) -> AudioBuffer:
            return speak(
                parts,
                voices,
                catalog,
                paragraph_pause_ms=pause,
                gpu=gpu,
                should_stop=control.should_stop,
                on_piece=on_piece,
            )

        def zip_work(control: JobControl) -> dict[str, Any]:
            return {"files": write_zip([(n, lambda p=p: make(p, control)) for n, p in scripts], options, control)}

        def clip_work(control: JobControl) -> dict[str, Any]:
            return {"clip": self._describe(make(scripts[0][1], control, control.step))}

        total = len(scripts) if to_zip else sum(isinstance(p, Speech) for p in scripts[0][1])
        self._send_json(HTTPStatus.ACCEPTED, self.server.jobs.start(total, zip_work if to_zip else clip_work))

    def _batch(self) -> None:
        data = self._read_json()
        options = _output(data)
        store = self.server.store
        files = [(_text(f, "name", 300) or "audio", _text(f, "id", 64)) for f in _items(data, "files")]
        items = [(name, read_file(lambda i=upload_id: store.upload(i))) for name, upload_id in files]

        def work(control: JobControl) -> dict[str, Any]:
            return {"files": write_zip(items, options, control)}

        self._send_json(HTTPStatus.ACCEPTED, self.server.jobs.start(len(items), work))

    def _job_state(self, job_id: str) -> None:
        self._send_json(HTTPStatus.OK, self.server.jobs.state(job_id))

    def _job_cancel(self, job_id: str) -> None:
        self._read_json()
        self._send_json(HTTPStatus.OK, self.server.jobs.cancel(job_id))

    def _job_download(self, job_id: str) -> None:
        with self.server.jobs.file(job_id).open("rb") as file:
            size = file.seek(0, 2)
            file.seek(0)
            self._headers(HTTPStatus.OK, "application/zip", size, "voiceforge.zip")
            while chunk := file.read(1024 * 1024):
                self.wfile.write(chunk)

    # --- voice models -----------------------------------------------------------------------------

    def _model_add(self) -> None:
        length = self._body_length(MAX_MODEL_BYTES, "application/octet-stream")
        self.server.models.add(self.query.get("name", ""), self._read, length)
        self._send_json(HTTPStatus.CREATED, {"models": self.server.models.list()})

    def _model_delete(self, name: str) -> None:
        self.server.models.delete(name)
        self._send_json(HTTPStatus.OK, {"models": self.server.models.list()})


def create_server(port: int = 47860, data_dir: Path | None = None) -> VoiceForgeServer:
    return VoiceForgeServer(("127.0.0.1", port), data_dir)


def main() -> None:
    parser = argparse.ArgumentParser(prog="voiceforge", description="Local audio editor and voice-over studio.")
    parser.add_argument("--port", type=int, default=47860, help="0 picks a free port")
    parser.add_argument("--open", action="store_true", help="open the page in the browser")
    args = parser.parse_args()
    try:
        server = create_server(args.port)
    except OSError:
        parser.exit(1, f"Port {args.port} is in use. VoiceForge may already be running; otherwise choose another --port.\n")
    url = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"VoiceForge is running at {url} (Ctrl+C stops it)", flush=True)
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
