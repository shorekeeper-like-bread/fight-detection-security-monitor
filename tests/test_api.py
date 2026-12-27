"""A9, A15 (B6, B12), đường đi trọn vẹn qua API. Chạy máy chủ uvicorn thật trên cổng tạm."""
import json
import socket
import threading
import time

import httpx
import pytest
import uvicorn
from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

from app.config import SettingsStore
from app.events import EventLog
from app.pipeline import Pipeline
from app.server import APP_ID, Broadcaster, create_app
from app.types import AlertEvent
from app.zones import ZoneManager
from tests.helpers import FakeCamera, FakePose, wait_for


class Rig:
    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.base = f"http://127.0.0.1:{self.port}"
        cast = Broadcaster()
        self.pose = FakePose()
        self.pipe = Pipeline(SettingsStore(tmp_path / "config" / "s.json"), EventLog(tmp_path / "alerts"),
                             ZoneManager(tmp_path / "config" / "z.json"), cast, lambda: self.pose)
        self.pipe.store.patch({"ui": {"pc_siren_fallback": False}, "clip": {"pre_s": 1, "post_s": 1, "max_s": 10}})
        self.cast = cast
        self.server = uvicorn.Server(uvicorn.Config(create_app(self.pipe, cast, self.port), log_config=None,
                                                    timeout_graceful_shutdown=2))
        self.thread = threading.Thread(target=self.server.run, kwargs={"sockets": [self.sock]}, daemon=True)
        self.thread.start()
        wait_for(lambda: self.server.started)
        self.http = httpx.Client(base_url=self.base, headers={"Origin": self.base, "Content-Type": "application/json"},
                                 timeout=15)

    def ws(self, **kw):
        return connect(f"ws://127.0.0.1:{self.port}/ws/telemetry", **{"origin": self.base, "proxy": None, **kw})

    def close(self):
        self.cast.close()
        self.server.should_exit = True
        t0 = time.perf_counter()
        self.thread.join(12)
        assert not self.thread.is_alive()
        return time.perf_counter() - t0


@pytest.fixture
def rig(tmp_path):
    r = Rig(tmp_path)
    yield r
    if r.thread.is_alive():
        r.close()


def test_foreign_requests_are_refused(rig):
    """A9"""
    h = httpx.Client(base_url=rig.base)
    assert h.get("/api/health").json()["app"] == APP_ID
    assert h.get("/api/state", headers={"Host": "evil.example"}).status_code == 403
    assert h.get("/api/state", headers={"Origin": "http://evil.example"}).status_code == 403
    assert h.get("/api/video_feed", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert h.post("/api/source/stop", json={}).status_code == 403  # thiếu Origin
    assert h.post("/api/source/stop", json={}, headers={"Origin": "null"}).status_code == 403
    assert h.post("/api/source/stop", content="{}", headers={"Origin": rig.base, "Content-Type": "text/plain"}).status_code == 403
    for origin in ("http://evil.example", None):
        with pytest.raises(WebSocketException):
            with rig.ws(origin=origin) as ws:
                ws.recv(timeout=2)
    for path in ("/docs", "/redoc", "/openapi.json", "/api/events/..%2f..%2fconfig%2fs.json/clip",
                 "/api/events/../../config/s.json/clip", "/..%5cserver.py", "/%2e%2e/server.py"):
        assert h.get(path).status_code == 404, path
    r = h.get("/")
    assert r.status_code == 200 and "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["cache-control"] == "no-store" and r.headers["cross-origin-resource-policy"] == "same-origin"


def test_web_files_use_no_outside_resources(rig):
    for name in ("", "app.css", "app.js"):
        text = rig.http.get("/" + name).text
        for bad in ("https://", "//cdn", "@import", "innerHTML", "eval("):
            assert bad not in text, (name, bad)


def test_settings_validation(rig):
    r = rig.http.put("/api/settings", json={"violence": {"threshold_pct": 60}})
    assert r.json()["violence"]["threshold_pct"] == 60
    r = rig.http.put("/api/settings", json={"ui": {"sharpen": False, "sharpen_pct": 90}})
    assert r.json()["ui"]["sharpen"] is False and r.json()["ui"]["siren"] is True
    for bad in ({"violence": {"threshold_pct": 5}}, {"ui": {"sharpen_pct": 101}}, {"violence": {"la": 1}}, {"x": 1}, {"violence": "a"}):
        assert rig.http.put("/api/settings", json=bad).status_code == 422
    assert rig.http.get("/api/state").json()["settings"]["violence"]["threshold_pct"] == 60
    new = rig.http.post("/api/settings/reset").json()
    assert new["violence"]["threshold_pct"] == 75 and new["ui"]["sharpen"] and new["ui"]["sharpen_pct"] == 50


def test_password_never_leaves_memory(rig, caplog):
    """B12: mật khẩu không có trong log, API, WebSocket, config."""
    secret = "BiMat_4711"
    cam = FakeCamera(auth=f"admin:{secret}")
    seen = []
    with rig.ws() as ws, caplog.at_level("DEBUG"):
        body = {"type": "url", "value": cam.url.replace("http://", f"http://admin:{secret}@")}
        seen.append(rig.http.post("/api/source", json=body).text)
        wait_for(lambda: rig.http.get("/api/state").json()["live"]["source"]["status"] == "live")
        seen += [rig.http.get("/api/state").text, rig.http.get("/api/events").text]
        seen.append(rig.http.post("/api/source", json={"type": "url", "value": 5, "password": secret}).text)
        seen += [ws.recv(timeout=2) for _ in range(20)]
    seen.append(caplog.text)
    cam.close()
    rig.close()
    files = [p.read_text("utf-8") for p in rig.tmp.rglob("*") if p.suffix in (".json", ".jsonl", ".log")]
    assert files and not any(secret in s for s in seen + files)
    assert any("***" in s for s in seen)


def test_full_path_from_camera_to_clip(rig):
    cam = FakeCamera(size=(1280, 720))
    http = rig.http
    assert http.get("/api/state").json()["live"]["mode"] == "black"
    with rig.ws() as ws:
        assert http.post("/api/source", json={"type": "url", "value": cam.url}).status_code == 200
        assert http.put("/api/display-mode", json={"mode": "align"}).status_code == 200
        assert http.put("/api/solo", json={"on": True}).status_code == 200
        got, end = [], time.time() + 25
        while time.time() < end:
            m = json.loads(ws.recv(timeout=5))
            got.append(m)
            if m["type"] == "event" and m["event"].get("clip_status") == "ready":
                break
        new = [m for m in got if m["type"] == "event" and m["change"] == "new"]
        assert new and new[0]["event"]["type"] == "fight" and new[0]["event"]["is_test"]
        tele = [m for m in got if m["type"] == "telemetry"]
        assert {"fps", "latency_ms", "score", "zones", "hints", "mode_seconds_left"} <= set(tele[-1])
        assert any(m["mode"] == "align" and m["solo"] for m in tele)
        eid = m["event"]["id"]
    r = http.get(f"/api/events/{eid}/clip", headers={"Range": "bytes=0-99"})
    assert r.status_code == 206 and len(r.content) == 100 and r.headers["content-type"] == "video/mp4"
    assert http.patch(f"/api/events/{eid}", json={"pinned": True}).json()["pinned"]
    # đổi nguồn: về nền đen, tắt Solo (B6)
    http.post("/api/source", json={"type": "url", "value": cam.url})
    wait_for(lambda: (s := http.get("/api/state").json()["live"])["mode"] == "black" and not s["solo"])
    assert http.delete(f"/api/events/{eid}").status_code == 200
    assert http.get(f"/api/events/{eid}/clip").status_code == 404
    cam.close()


def test_mjpeg_viewers_are_limited_and_shutdown_is_quick(rig):
    cam = FakeCamera()
    rig.http.post("/api/source", json={"type": "url", "value": cam.url})
    clients = [httpx.Client(base_url=rig.base, timeout=5) for _ in range(3)]
    streams = [c.stream("GET", "/api/video_feed") for c in clients]
    its = []
    for s in streams:
        r = s.__enter__()
        its.append(r.iter_bytes())
        assert b"image/jpeg" in next(its[-1]) + next(its[-1])
    assert rig.http.get("/api/video_feed").status_code == 503
    streams[0].__exit__(None, None, None)
    wait_for(lambda: len(rig.cast.viewers) == 2, 5)
    took = rig.close()
    cam.close()
    print(f"\ntắt trong {took:.1f} s khi còn người xem")
    assert took <= 5


def test_zones_api(rig):
    square = [[.1, .1], [.5, .1], [.5, .5], [.1, .5]]
    z = {"zones": [{"name": "Cửa", "points": square}]}
    assert rig.http.put("/api/zones", json=z).status_code == 400  # chưa có nguồn
    cam = FakeCamera()
    rig.http.post("/api/source", json={"type": "url", "value": cam.url})
    got = rig.http.put("/api/zones", json=z).json()["zones"]
    assert got[0]["name"] == "Cửa"
    turned = rig.http.put("/api/source/turn", json={"rotate": 90, "mirror": False}).json()["zones"]
    assert turned[0]["points"][0] == pytest.approx([.9, .1])
    again = rig.http.post("/api/source", json={"type": "url", "value": cam.url}).json()  # nối lại: giữ chiều đã xoay
    assert again["live"]["source"]["rotate"] == 90 and again["zones"] == turned
    reset = rig.http.post("/api/source", json={"type": "url", "value": cam.url, "rotate": 0}).json()
    assert reset["live"]["source"]["rotate"] == 0
    bad = {"zones": [{"points": [[0, 0], [1, 1], [1, 0], [0, 1]]}]}
    r = rig.http.put("/api/zones", json=bad)
    assert r.status_code == 400 and "cắt nhau" in r.json()["detail"]
    cam.close()


def test_pc_siren_only_when_no_tab_can_play(rig, monkeypatch):
    rang = []
    monkeypatch.setattr("app.alarm.PcSiren.ring", lambda self, times=4: rang.append(1))
    rig.pipe.store.patch({"ui": {"pc_siren_fallback": True}})

    def event(n):
        return AlertEvent(f"20260101_00000{n}_fight_abcd", "fight", time.time())
    rig.pipe.events.add(event(1))
    assert len(rang) == 1
    with rig.ws() as ws:
        ws.send(json.dumps({"audio_ready": True}))
        wait_for(rig.cast.audio_ready, 3)
        rig.pipe.events.add(event(2))
        assert len(rang) == 1
    rig.pipe.store.patch({"ui": {"siren": False}})
    rig.pipe.events.add(event(3))
    assert len(rang) == 1


def test_address_is_remembered_and_wrong_alarms_are_marked(rig, monkeypatch):
    cam = FakeCamera()
    assert rig.http.post("/api/source", json={"type": "url", "value": cam.url}).status_code == 200
    assert rig.http.get("/api/state").json()["settings"]["ui"]["last_url"] == cam.url
    assert rig.http.post("/api/source", json={"type": "url", "value": cam.url + "?pwd=x"}).status_code == 200
    assert rig.http.get("/api/state").json()["settings"]["ui"]["last_url"] == cam.url
    cam.close()
    eid = "20260101_000000_fight_abcd"
    rig.pipe.events.add(AlertEvent(eid, "fight", 1.0, 2.0, 80, clip_status="failed", pinned=True))
    e = rig.http.patch(f"/api/events/{eid}", json={"wrong": True}).json()
    assert e["wrong"] and e["pinned"]
    assert not rig.http.patch(f"/api/events/{eid}", json={"pinned": False}).json()["pinned"]
    assert rig.http.get("/api/advice").json()["wrong"] == 1
    monkeypatch.setattr("app.server.find_phones", lambda: {"found": [], "networks": ["x"]})
    assert rig.http.post("/api/cameras/find", json={}).json()["networks"] == ["x"]
    assert httpx.post(rig.base + "/api/cameras/find", json={}).status_code == 403  # trang lạ không bắt máy dò mạng được
