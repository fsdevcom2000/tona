import io
import math
import shutil
import struct
import subprocess
import threading
import time
import wave
from datetime import datetime
from functools import partial
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.schedule import occurrence
from zoneinfo import ZoneInfo
from test_app import HEADERS, PASSWORD, sign_in


def wav(seconds: int) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(8000)
        out.writeframes(b"".join(struct.pack("<h", int(3000 * math.sin(i / 3))) for i in range(8000 * seconds)))
    return buffer.getvalue()


@pytest.fixture
def station():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.end_headers()
            data = wav(30)
            try:
                for i in range(0, len(data), 8000):
                    self.wfile.write(data[i:i + 8000])
                    time.sleep(0.2)
            except OSError:
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/live"
    server.shutdown()


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")
def test_record_stop_download_delete(tmp_path, station):
    cfg = Settings(data_dir=tmp_path, static_dir=tmp_path / "no", admin_password=PASSWORD, allow_loopback=True)
    with TestClient(create_app(cfg)) as client:
        sign_in(client)
        client.post("/api/sources", json={"type": "stream", "url": station}, headers=HEADERS)
        station_id = client.get("/api/stations").json()["items"][0]["id"]
        client.put("/api/auth/recording", json={"bitrate": 64}, headers=HEADERS)
        assert client.put("/api/auth/recording", json={"bitrate": 320}, headers=HEADERS).status_code == 422
        body = {"stationId": station_id, "minutes": 1}
        assert client.post("/api/recordings", json={**body, "minutes": 121}, headers=HEADERS).status_code == 422

        made = client.post("/api/recordings", json=body, headers=HEADERS).json()
        assert made["status"] == "recording" and made["bitrate"] == 64
        assert client.post("/api/recordings", json=body, headers=HEADERS).json()["code"] == "record_overlap"
        later = {**body, "startAt": int(time.time()) + 3600}
        planned = client.post("/api/recordings", json=later, headers=HEADERS).json()
        assert planned["status"] == "scheduled"

        time.sleep(2)
        assert client.post(f"/api/recordings/{made['id']}/stop", headers=HEADERS).status_code == 204
        items = {r["id"]: r for r in client.get("/api/recordings").json()["items"]}
        assert items[made["id"]]["status"] == "done"
        response = client.get(f"/api/recordings/{made['id']}/file")
        assert response.content[:4] == b"OggS" and b"OpusHead" in response.content[:200]
        part = client.get(f"/api/recordings/{made['id']}/file", headers={"Range": "bytes=0-99"})
        assert part.status_code == 206

        other = TestClient(client.app)
        assert other.get(f"/api/recordings/{made['id']}/file").status_code == 401
        for recording in (made, planned):
            assert client.delete(f"/api/recordings/{recording['id']}", headers=HEADERS).status_code == 204
        assert client.get("/api/recordings").json()["items"] == []
        assert not list((tmp_path / "recordings").iterdir())


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")
def test_record_hls(tmp_path):
    media = tmp_path / "media"
    media.mkdir()
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=duration=6", "-c:a", "aac", "-f", "hls",
         "-hls_time", "2", "-hls_list_size", "0", str(media / "live.m3u8")],
        check=True,
    )

    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(media)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    cfg = Settings(data_dir=tmp_path / "data", static_dir=tmp_path / "no", admin_password=PASSWORD,
                   allow_loopback=True)
    try:
        with TestClient(create_app(cfg)) as client:
            sign_in(client)
            url = f"http://127.0.0.1:{server.server_port}/live.m3u8"
            client.post("/api/sources", json={"type": "stream", "url": url}, headers=HEADERS)
            station_id = client.get("/api/stations").json()["items"][0]["id"]
            made = client.post("/api/recordings", json={"stationId": station_id, "minutes": 1}, headers=HEADERS)
            time.sleep(3)
            client.post(f"/api/recordings/{made.json()['id']}/stop", headers=HEADERS)
            item = client.get("/api/recordings").json()["items"][0]
            assert item["status"] == "done" and item["size"] > 10_000
    finally:
        server.shutdown()


def test_weekly_times_keep_the_local_hour_across_dst():
    berlin = ZoneInfo("Europe/Berlin")
    friday = int(datetime(2027, 3, 26, 12, 0, tzinfo=berlin).timestamp())
    first = occurrence("0", "08:30", "Europe/Berlin", friday)  # Monday after the clocks changed
    assert datetime.fromtimestamp(first, berlin).strftime("%a %d %H:%M") == "Mon 29 08:30"
    daily = occurrence("0123456", "08:30", "Europe/Berlin", first + 60)
    assert daily - first == 86400


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")
def test_repeating_recording(tmp_path, station):
    cfg = Settings(data_dir=tmp_path, static_dir=tmp_path / "no", admin_password=PASSWORD, allow_loopback=True)
    with TestClient(create_app(cfg)) as client:
        sign_in(client)
        client.post("/api/sources", json={"type": "stream", "url": station}, headers=HEADERS)
        station_id = client.get("/api/stations").json()["items"][0]["id"]
        start = int(time.time()) + 3600
        body = {"stationId": station_id, "minutes": 5, "startAt": start, "days": list(range(7)), "timezone": "UTC"}
        made = client.post("/api/recordings", json=body, headers=HEADERS).json()
        assert made["days"] == list(range(7)) and made["status"] == "scheduled"
        # The same time two days later collides with the series.
        single = {"stationId": station_id, "minutes": 5, "startAt": made["startAt"] + 2 * 86400}
        assert client.post("/api/recordings", json=single, headers=HEADERS).json()["code"] == "record_overlap"
        bad = {**body, "timezone": "Nowhere/City"}
        assert client.post("/api/recordings", json=bad, headers=HEADERS).status_code == 422

        # Its time has come: this occurrence starts and the next one is planned.
        db = client.app.state.db
        db.conn.execute("UPDATE recordings SET start_at = ?", (int(time.time()),))
        client.portal.call(client.app.state.recorder.run_due)  # inside the event loop of the app
        items = client.get("/api/recordings").json()["items"]
        assert sorted((i["status"], len(i["days"])) for i in items) == [("recording", 0), ("scheduled", 7)]
