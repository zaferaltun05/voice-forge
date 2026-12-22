import json
import os
import threading
import urllib.error
import urllib.request

from voiceforge.dsp import read_wav_bytes
from voiceforge.server import WEB_DIR, create_server
from voiceforge.tts import list_windows_sapi_voices, synthesize_windows_sapi_wav


def test_en_tr_locale_key_parity():
    en = json.loads((WEB_DIR / "locales" / "en.json").read_text(encoding="utf-8"))
    tr = json.loads((WEB_DIR / "locales" / "tr.json").read_text(encoding="utf-8"))
    assert sorted(en.keys()) == sorted(tr.keys())
    for k in en:
        assert en[k].strip() and tr[k].strip()


def test_windows_sapi_tts_real_synthesis():
    if os.name != "nt":
        return
    voices = list_windows_sapi_voices()
    if not voices:
        return
    wav = synthesize_windows_sapi_wav("Hello VoiceForge local studio test.")
    audio = read_wav_bytes(wav)
    assert audio.duration_sec > 0.3
    assert audio.sample_rate >= 8000


def test_http_server_security_and_processing():
    server = create_server("127.0.0.1", 0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        # 1. Valid GET /api/meta
        with opener.open(f"{base}/api/meta") as r:
            meta = json.loads(r.read().decode("utf-8"))
        assert meta["version"] == "1.0.0"

        # 2. Foreign Origin rejected (403)
        evil_origin_req = urllib.request.Request(
            f"{base}/api/process",
            data=b"{}",
            headers={"Content-Type": "application/json", "Origin": "https://evil.example"},
            method="POST",
        )
        try:
            opener.open(evil_origin_req)
            assert False, "Expected 403 for foreign Origin"
        except urllib.error.HTTPError as e:
            assert e.code == 403

        # 3. Non-JSON Content-Type rejected (415)
        bad_ctype = urllib.request.Request(
            f"{base}/api/process",
            data=b"{}",
            headers={"Content-Type": "text/plain"},
            method="POST",
        )
        try:
            opener.open(bad_ctype)
            assert False, "Expected 415 for text/plain"
        except urllib.error.HTTPError as e:
            assert e.code == 415

        # 4. Malformed JSON rejected (400)
        bad_json = urllib.request.Request(
            f"{base}/api/process",
            data=b"{not-json",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            opener.open(bad_json)
            assert False, "Expected 400 for malformed JSON"
        except urllib.error.HTTPError as e:
            assert e.code == 400

        # 5. Valid POST /api/process
        ok_req = urllib.request.Request(
            f"{base}/api/process",
            data=json.dumps({"denoise_strength": 0.7, "highpass_hz": 80, "normalize_mode": "rms", "target_dbfs": -16.0}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(ok_req) as r:
            res = json.loads(r.read().decode("utf-8"))
        assert res["wav_b64"].startswith("data:audio/wav;base64,")
        assert len(res["peaks"]) == 220
    finally:
        server.shutdown()
        server.server_close()
