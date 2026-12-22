import http.client
import io
import json
import re
import threading
import time
import zipfile

import pytest

from voiceforge.codecs import find_tool, read_audio_bytes, read_wav_bytes, write_wav_bytes
from voiceforge.dsp import generate_demo_signal
from voiceforge.server import WEB_DIR, create_server

BINARY = "application/octet-stream"
JSON = {"Content-Type": "application/json"}


class Client:
    def __init__(self, server):
        self.port = server.server_address[1]

    def raw(self, method, path, body=b"", headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        try:
            connection.putrequest(method, path, skip_host="Host" in (headers or {}))
            for key, value in {"Content-Length": str(len(body)), **(headers or {})}.items():
                if value is not None:
                    connection.putheader(key, value)
            connection.endheaders()
            if body:
                connection.send(body)
            response = connection.getresponse()
            return response.status, response.headers, response.read()
        finally:
            connection.close()

    def post(self, path, data):
        body, kind = (data, BINARY) if isinstance(data, bytes) else (json.dumps(data).encode(), "application/json")
        status, _, answer = self.raw("POST", path, body, {"Content-Type": kind})
        return status, json.loads(answer)

    def job(self, path, data):
        status, state = self.post(path, data)
        assert status == 202, state
        while state["status"] in ("queued", "running"):
            time.sleep(0.05)
            state = json.loads(self.raw("GET", f"/api/jobs/{state['id']}")[2])
        return state

    def download(self, state):
        status, _, data = self.raw("GET", f"/api/jobs/{state['id']}/download")
        assert status == 200
        return zipfile.ZipFile(io.BytesIO(data))


@pytest.fixture
def client(tmp_path):
    server = create_server(0, tmp_path / "data")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield Client(server)
    server.shutdown()
    server.server_close()


def demo(client):
    status, clip = client.post("/api/clips/demo", {})
    assert status == 201
    return clip


def test_only_the_own_page_is_answered(client):
    own = f"127.0.0.1:{client.port}"
    assert client.raw("POST", "/api/clips/demo", b"{}", {**JSON, "Origin": f"http://{own}"})[0] == 201
    for headers in (
        {"Host": "evil.example"},
        {"Host": ""},
        {"Host": f"127.0.0.1:{client.port + 1}"},
        {"Host": "[bad"},
        {"Origin": "https://evil.example"},
        {"Origin": "null"},
        {"Origin": f"https://{own}"},
    ):
        assert client.raw("POST", "/api/clips/demo", b"{}", {**JSON, **headers})[0] == 403, headers
        assert client.raw("GET", "/api/meta", headers=headers)[0] == 403, headers


def test_malformed_requests_get_a_clear_answer(client):
    for body in (b"", b"{", b"[]", b"\xff", b"[" * 100_000, b'{"op": "trim", "start_ms": NaN}'):
        assert client.raw("POST", f"/api/clips/{demo(client)['id']}/edit", body, JSON)[0] == 400, body[:20]
    assert client.raw("POST", "/api/clips/demo", b"{}", {"Content-Type": "text/plain"})[0] == 415
    assert client.raw("POST", "/api/clips/demo", b"", {**JSON, "Content-Length": None})[0] == 411
    assert client.raw("POST", "/api/clips/demo", b" " * 3_000_000, JSON)[0] == 413
    assert client.raw("GET", "//[")[0] in (400, 404)
    for path in ("/%00", "/../server.py", "/..%5cserver.py", "/api/", "/api/jobs/ab", "/api/jobs/ab/download"):
        assert client.raw("GET", path)[0] == 404, path


def test_editing_creates_new_clips_and_keeps_the_old_one(client):
    clip = demo(client)
    assert clip["stats"]["duration_sec"] == 2.0 and len(clip["peaks"]) == 900
    edit = f"/api/clips/{clip['id']}/edit"
    status, trimmed = client.post(edit, {"op": "trim", "start_ms": 500, "end_ms": 1000})
    assert (status, trimmed["stats"]["duration_sec"]) == (201, 0.5)
    assert client.post(edit, {"op": "cut", "start_ms": 500, "end_ms": 1000})[1]["stats"]["duration_sec"] == 1.495
    joined = client.post(edit, {"op": "join", "other": trimmed["id"], "gap_ms": 100})[1]
    assert joined["stats"]["duration_sec"] == 2.6
    loud = client.post(edit, {"op": "effects", "denoise_strength": 0.5, "normalize_mode": "rms", "target_dbfs": -16})[1]
    assert loud["stats"]["rms_dbfs"] == pytest.approx(-16, abs=0.5)
    _, headers, wav = client.raw("GET", f"/api/clips/{clip['id']}/audio?name=G%C3%BCn%20bir.mp3&bits=24")
    assert headers["Content-Disposition"] == "attachment; filename*=UTF-8''G%C3%BCn%20bir.wav"
    assert read_wav_bytes(wav).num_frames == 44100


@pytest.mark.parametrize(
    "edit",
    [
        {},
        {"op": "erase"},
        {"op": ["trim"]},
        {"op": "trim", "start_ms": "0"},
        {"op": "trim", "start_ms": 900, "end_ms": 100},
        {"op": "effects", "denoise_strength": 7},
        {"op": "effects", "target_channels": True},
        {"op": "effects", "target_sample_rate": 1},
        {"op": "join", "other": "0"},
    ],
)
def test_wrong_values_are_refused(client, edit):
    status, answer = client.post(f"/api/clips/{demo(client)['id']}/edit", edit)
    assert status in (400, 410) and answer["message"]


def test_files_that_are_not_audio(client):
    assert client.post("/api/clips", b"")[1]["error"] in ("bad_audio", "ffmpeg_missing")
    assert client.post("/api/clips", b"hello" * 100)[1]["error"] in ("bad_audio", "ffmpeg_missing")
    assert client.post("/api/clips/abcdef/edit", {"op": "trim", "end_ms": 1})[0] == 410


def test_batch_keeps_equal_names_and_reports_broken_files(client):
    good = write_wav_bytes(generate_demo_signal())
    files = []
    for name, data in (("a/Ses.wav", good), ("b/ses.wav", good), ("bozuk.wav", b"RIFF"), ("con.wav", good)):
        files.append({"name": name, "id": client.post("/api/uploads", data)[1]["id"]})
    effects = {"normalize_mode": "peak", "target_dbfs": -3, "target_sample_rate": 48000, "target_channels": 2}
    state = client.job("/api/batch", {"files": files, "effects": effects, "bit_depth": 24})
    assert (state["status"], state["done"], state["result"]) == ("done", 4, {"files": 3})
    assert [e["name"] for e in state["errors"]] == ["bozuk.wav"]
    archive = client.download(state)
    assert archive.namelist() == ["Ses.wav", "ses (2).wav", "_con.wav"]
    audio = read_wav_bytes(archive.read("Ses.wav"))
    assert (audio.sample_rate, audio.channels) == (48000, 2)


def test_batch_without_any_usable_file(client):
    assert client.post("/api/batch", {"files": []})[0] == 400
    assert client.post("/api/batch", {"files": [{"id": 3}]})[0] == 400
    state = client.job("/api/batch", {"files": [{"name": "x.wav", "id": "abc"}]})
    assert state["status"] == "failed"
    assert client.raw("GET", f"/api/jobs/{state['id']}/download")[0] == 404


def test_speech_into_the_editor_and_into_a_zip(client, windows_voices):
    voices = {"": {"voice": windows_voices[0]["id"], "rate": 1.5}}
    items = [{"name": "Bölüm 1.txt", "text": "One two.\n\nThree four."}]
    state = client.job("/api/speech", {"items": items, "voices": voices})
    assert (state["status"], state["total"], state["done"]) == ("done", 2, 2), state
    assert state["result"]["clip"]["stats"]["duration_sec"] > 1
    fmt = "mp3" if find_tool("ffmpeg") else "wav"
    request = {"items": items, "voices": voices, "target": "zip", "split": True, "format": fmt}
    archive = client.download(client.job("/api/speech", request))
    assert archive.namelist() == [f"Bölüm 1-001.{fmt}", f"Bölüm 1-002.{fmt}"]
    assert read_audio_bytes(archive.read(archive.namelist()[0])).duration_sec > 0.3


def test_a_running_job_can_be_cancelled_and_blocks_a_second_one(client, windows_voices):
    voices = {"": {"voice": windows_voices[0]["id"]}}
    request = {"items": [{"name": "x", "text": "\n\n".join(["A long sentence to speak."] * 2000)}], "voices": voices}
    status, state = client.post("/api/speech", request)
    assert status == 202
    assert client.post("/api/speech", request)[1]["error"] == "busy"
    assert client.post(f"/api/jobs/{state['id']}/cancel", {})[0] == 200
    deadline = time.monotonic() + 10
    while json.loads(client.raw("GET", f"/api/jobs/{state['id']}")[2])["status"] != "cancelled":
        assert time.monotonic() < deadline
        time.sleep(0.05)


def test_speech_input_is_checked(client):
    good = {"items": [{"name": "x", "text": "Hello"}], "voices": {"": {"voice": "nobody"}}}
    assert client.post("/api/speech", good)[1]["error"] == "voice_missing"
    assert client.post("/api/speech", {**good, "items": [{"text": " "}]})[1]["error"] == "script_empty"
    for change in ({"voices": {}}, {"voices": {"": {"voice": "x", "rate": 9}}}, {"items": "x"}, {"gpu": 1}, {"target": 1}):
        assert client.post("/api/speech", {**good, **change})[0] == 400, change
    answer = client.post("/api/script", {"text": "[Ali] Hi\n\n[Oya] Hello"})[1]
    assert answer == {"speakers": ["Ali", "Oya"], "paragraphs": 2}


def test_models_can_be_added_and_deleted(client):
    config = json.dumps({"audio": {"sample_rate": 22050}, "language": {"code": "tr_TR"}}).encode()
    assert client.post("/api/models?name=v.onnx", b"model")[0] == 201
    assert client.post("/api/models?name=v.onnx.json", config)[1]["models"][0]["ready"]
    assert client.post("/api/models?name=..%2Fv.onnx", b"x")[1]["error"] == "bad_model"
    assert client.raw("DELETE", "/api/models/..%2Fv")[0] == 404
    assert client.raw("DELETE", "/api/models/v")[0] == 200
    assert json.loads(client.raw("GET", "/api/meta")[2])["models"] == []


def test_no_path_of_this_computer_is_sent_to_the_page(client):
    assert set(json.loads(client.raw("GET", "/api/meta")[2])["tools"].values()) <= {True, False}


# --- Page -----------------------------------------------------------------------------------------


def test_every_text_exists_in_both_languages():
    catalogs = [json.loads((WEB_DIR / "locales" / f"{lang}.json").read_text("utf-8")) for lang in ("en", "tr")]
    assert catalogs[0].keys() == catalogs[1].keys()
    for key in catalogs[0]:
        assert catalogs[0][key].strip() and catalogs[1][key].strip()
        assert set(re.findall(r"\{\w+\}", catalogs[0][key])) == set(re.findall(r"\{\w+\}", catalogs[1][key])), key
    page = "".join(p.read_text("utf-8") for p in WEB_DIR.iterdir() if p.suffix in (".html", ".js"))
    used = set(re.findall(r'data-i18n(?:-label)?="([\w.]+)"', page)) | set(re.findall(r'\bt\(\s*"([\w.]+)"', page))
    assert used <= catalogs[0].keys(), used - catalogs[0].keys()
    unused = {k for k in catalogs[0] if f'"{k}"' not in page and not k.startswith("error.")}
    assert not unused


def test_every_error_code_has_a_text():
    code = "".join(p.read_text("utf-8") for p in WEB_DIR.parent.glob("*.py"))
    codes = set(re.findall(r'AudioError\(\s*"(\w+)"', code)) | set(re.findall(r'HTTPStatus\.\w+, "(\w+)"', code))
    english = json.loads((WEB_DIR / "locales" / "en.json").read_text("utf-8"))
    assert len(codes) > 12
    assert {f"error.{c}" for c in codes} <= english.keys()
