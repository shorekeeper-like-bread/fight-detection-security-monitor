"""API, MJPEG, WebSocket và lớp bảo vệ. Chỉ phát SafeFrame và số liệu, không bao giờ cầm ảnh gốc."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import time
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from typing import Literal

import cv2
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from starlette.datastructures import Headers, MutableHeaders

from app.alarm import PcSiren
from app.capture import SourceError, make_source, scan_usb
from app.config import SettingsStore
from app.events import EventLog
from app.find_phone import find_phones
from app.pick_file import pick
from app.pipeline import Pipeline
from app.types import SafeFrame

log = logging.getLogger("server")

APP_ID = "au-da-khung-xuong"
WEB = Path(__file__).parent / "web"
MAX_VIEWERS = 3
AUDIO_WAIT_S = 5.0


class _Client:
    """Một tab trình duyệt: số liệu chỉ giữ bản mới nhất, sự kiện thì giữ đủ."""

    def __init__(self):
        self.latest: str | None = None
        self.events: deque[str] = deque(maxlen=500)
        self.wake = asyncio.Event()


class Broadcaster:
    """Cầu nối từ luồng xử lý sang asyncio. Cài đặt giao diện Sink của Pipeline."""

    def __init__(self):
        self.loop: asyncio.AbstractEventLoop | None = None
        self.closing = False
        self.clients: set[_Client] = set()
        self.viewers: set[asyncio.Event] = set()
        self.jpeg: tuple[int, bytes] = (0, b"")
        self._last: SafeFrame | None = None
        self._lock = threading.Lock()
        self.audio_ok = 0.0

    def _call(self, fn, *args) -> None:
        loop = self.loop
        if loop is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(fn, *args)
            except RuntimeError:  # vòng lặp vừa đóng
                pass

    # ---- hình ----
    def frame(self, f: SafeFrame) -> None:
        if not isinstance(f, SafeFrame):
            raise TypeError("Chỉ được phát SafeFrame")
        self._last = f
        if self.viewers:
            self._encode(f)
            self._call(self._wake_viewers)

    def _encode(self, f: SafeFrame) -> None:
        ok, buf = cv2.imencode(".jpg", f.bgr, [cv2.IMWRITE_JPEG_QUALITY, 82])
        if ok:
            with self._lock:
                self.jpeg = (self.jpeg[0] + 1, buf.tobytes())

    def _wake_viewers(self) -> None:
        for v in self.viewers:
            v.set()

    async def mjpeg(self):
        """Luồng ảnh cho thẻ <img>. Kết thúc khi người xem rời đi hoặc ứng dụng tắt."""
        wake, seq = asyncio.Event(), -1
        self.viewers.add(wake)
        try:
            if self._last is not None:
                await asyncio.to_thread(self._encode, self._last)
            yield b"--frame\r\n"
            while not self.closing:
                n, data = self.jpeg
                if data and n != seq:
                    seq = n
                    # ranh giới đặt ngay sau ảnh để trình duyệt vẽ liền, không chờ ảnh kế tiếp
                    yield (b"Content-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(data)) + data + \
                        b"\r\n--frame\r\n"
                wake.clear()
                try:
                    await asyncio.wait_for(wake.wait(), 1.0)
                except TimeoutError:
                    seq = -1  # đứng hình: gửi lại để phát hiện người xem đã đóng tab
        finally:
            self.viewers.discard(wake)

    # ---- số liệu và sự kiện ----
    def telemetry(self, data: dict) -> None:
        if self.clients:
            self._call(self._set_latest, json.dumps(data, ensure_ascii=False))

    def event(self, kind: str, event: dict) -> None:
        self._call(self._push_event, json.dumps({"type": "event", "change": kind, "event": event}, ensure_ascii=False))

    def _set_latest(self, text: str) -> None:
        for c in self.clients:
            c.latest = text
            c.wake.set()

    def _push_event(self, text: str) -> None:
        for c in self.clients:
            c.events.append(text)
            c.wake.set()

    def audio_ready(self) -> bool:
        return time.monotonic() - self.audio_ok <= AUDIO_WAIT_S and bool(self.clients)

    def close(self) -> None:
        self.closing = True
        self._call(self._wake_viewers)


class Guard:
    """Chặn trang web lạ gọi vào ứng dụng qua trình duyệt của người dùng (bất biến B8)."""

    def __init__(self, app, port: int):
        self.app = app
        self.hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        self.origins = {f"http://{h}" for h in self.hosts}
        ws = " ".join(f"ws://{h}" for h in sorted(self.hosts))
        self.extra = {
            "Cache-Control": "no-store",
            "Cross-Origin-Resource-Policy": "same-origin",
            "Cross-Origin-Opener-Policy": "same-origin",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": f"default-src 'self'; connect-src 'self' {ws}; img-src 'self' data:; "
                                       "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
        }

    def _allowed(self, scope) -> bool:
        h = Headers(scope=scope)
        origin = h.get("origin")
        if h.get("host") not in self.hosts or (origin is not None and origin not in self.origins):
            return False
        if scope["type"] == "websocket":
            return origin is not None
        if scope["path"].startswith("/api/") and h.get("sec-fetch-site") in ("cross-site", "same-site"):
            return False
        if scope["method"] in ("GET", "HEAD"):
            return True
        return origin is not None and h.get("content-type", "").split(";")[0].strip() == "application/json"

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        if not self._allowed(scope):
            if scope["type"] == "websocket":
                await receive()
                return await send({"type": "websocket.close", "code": 1008})
            return await JSONResponse({"detail": "Yêu cầu bị từ chối"}, 403)(scope, receive, send)

        async def guarded(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for k, v in self.extra.items():
                    headers[k] = v
            await send(message)
        await self.app(scope, receive, guarded)


class SourceIn(BaseModel):
    type: Literal["url", "usb", "file"]
    value: str = Field(max_length=1000)
    username: str = Field("", max_length=200)
    password: str = Field("", max_length=200)
    rotate: Literal[0, 90, 180, 270] | None = None  # bỏ trống: dùng lại chiều lần trước của nguồn này
    mirror: bool | None = None


class TurnIn(BaseModel):
    rotate: Literal[0, 90, 180, 270]
    mirror: bool


class PlaybackIn(BaseModel):
    action: Literal["pause", "resume", "restart", "loop"]
    value: bool = True


class ModeIn(BaseModel):
    mode: Literal["black", "align", "face"]


class SoloIn(BaseModel):
    on: bool


class ZoneIn(BaseModel):
    id: str = Field("", max_length=32)
    name: str = Field("", max_length=80)
    points: list[tuple[float, float]] = Field(max_length=40)


class ZonesIn(BaseModel):
    zones: list[ZoneIn] = Field(max_length=8)


class MarkIn(BaseModel):
    pinned: bool | None = None
    wrong: bool | None = None


def create_app(pipeline: Pipeline, cast: Broadcaster, port: int) -> FastAPI:
    store: SettingsStore = pipeline.store
    events: EventLog = pipeline.events
    siren, dialog, search = PcSiren(), threading.Lock(), threading.Lock()

    def on_event(kind: str, event: dict) -> None:
        cast.event(kind, event)
        ui = store.current.ui
        if kind == "new" and ui.siren and ui.pc_siren_fallback and not cast.audio_ready():
            siren.ring(4 if event["type"] in ("fight", "zone") else 2)

    async def housekeeping():
        while True:
            try:
                await asyncio.to_thread(events.cleanup, store.current.clip)
            except OSError:
                log.exception("Lỗi khi dọn clip cũ, một giờ nữa thử lại")
            await asyncio.sleep(3600)

    @asynccontextmanager
    async def lifespan(_):
        cast.loop = asyncio.get_running_loop()
        events.on_change = on_event
        pipeline.start()
        chore = asyncio.create_task(housekeeping())
        yield
        chore.cancel()
        cast.close()
        await asyncio.to_thread(pipeline.close)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(RequestValidationError)
    async def bad_request(_: Request, exc: RequestValidationError):
        # không trả lại dữ liệu đã nhập vì trong đó có thể có mật khẩu camera
        where = ", ".join(sorted({str(e["loc"][-1]) for e in exc.errors()}))
        return JSONResponse({"detail": f"Dữ liệu gửi lên không đúng: {where}"}, 422)

    def zones() -> dict:
        return {"zones": pipeline.zones.list(), "previous": len(pipeline.zones.previous())}

    def state() -> dict:
        return {"settings": store.current.model_dump(), "live": pipeline.snapshot(), **zones()}

    @app.get("/api/health")
    async def health():
        return {"app": APP_ID, "ready": True, "model_loaded": pipeline.pose is not None,
                "device": pipeline.pose.device_name if pipeline.pose is not None else ""}

    @app.get("/api/state")
    async def get_state():
        return state()

    @app.put("/api/settings")
    async def put_settings(changes: dict):
        try:
            new = await asyncio.to_thread(store.patch, changes)
        except (ValidationError, TypeError) as e:
            names = ", ".join(str(x["loc"][-1]) for x in e.errors()) if isinstance(e, ValidationError) else ""
            raise HTTPException(422, f"Giá trị cài đặt ngoài khoảng cho phép: {names}") from None
        pipeline.redraw()
        return new.model_dump()

    @app.post("/api/settings/reset")
    async def reset_settings():
        new = await asyncio.to_thread(store.reset_sliders)
        pipeline.redraw()
        return new.model_dump()

    @app.get("/api/cameras/scan")
    async def scan():
        src = pipeline.source
        busy = int(src.value) if src and src.kind == "usb" else None
        return {"cameras": await asyncio.to_thread(scan_usb, busy)}

    @app.post("/api/cameras/find")
    async def find():
        if not search.acquire(blocking=False):
            raise HTTPException(409, "Đang tìm rồi, chờ vài giây")
        try:
            return await asyncio.to_thread(find_phones)
        finally:
            search.release()

    @app.post("/api/source")
    async def open_source(s: SourceIn):
        try:
            src = make_source(s.type, s.value, s.username, s.password)
        except SourceError as e:
            raise HTTPException(400, str(e)) from None
        rotate, mirror = pipeline.last_turn(src.kind, src.value)
        src = replace(src, rotate=rotate if s.rotate is None else s.rotate, mirror=mirror if s.mirror is None else s.mirror)
        await asyncio.to_thread(pipeline.open_source, src)
        if src.kind == "url" and src.value != store.current.ui.last_url:
            try:
                await asyncio.to_thread(store.patch, {"ui": {"last_url": src.value}})
            except (ValidationError, OSError):
                pass  # địa chỉ có tham số riêng (có thể là mật khẩu) hoặc quá dài: không nhớ
        return state()

    @app.put("/api/source/turn")
    async def turn_source(t: TurnIn):
        pipeline.turn(t.rotate, t.mirror)
        return zones()

    @app.post("/api/source/pick-file")
    async def pick_file():
        if not dialog.acquire(blocking=False):
            raise HTTPException(409, "Hộp thoại chọn video đang mở, có thể nằm sau cửa sổ này")
        try:
            return {"path": await asyncio.to_thread(pick)}
        except Exception:
            log.exception("Hộp thoại chọn file hỏng")
            raise HTTPException(500, "Không mở được hộp thoại. Hãy dán đường dẫn video vào ô.") from None
        finally:
            dialog.release()

    @app.post("/api/source/playback")
    async def playback(p: PlaybackIn):
        pipeline.playback(p.action, p.value)
        return pipeline.source_state()

    @app.post("/api/source/stop")
    async def stop_source():
        await asyncio.to_thread(pipeline.stop_source)
        return state()

    @app.put("/api/display-mode")
    async def display_mode(m: ModeIn):
        pipeline.set_mode(m.mode)
        return {"mode": m.mode}

    @app.put("/api/solo")
    async def solo(s: SoloIn):
        pipeline.set_solo(s.on)
        return {"solo": s.on}

    @app.get("/api/zones")
    async def get_zones():
        return zones()

    @app.put("/api/zones")
    async def put_zones(z: ZonesIn):
        try:
            await asyncio.to_thread(pipeline.zones.save, [x.model_dump() for x in z.zones])
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return zones()

    @app.post("/api/zones/reuse")
    async def reuse_zones():
        await asyncio.to_thread(pipeline.zones.reuse_previous)
        return zones()

    @app.get("/api/events")
    async def list_events():
        return {"events": events.list()}

    @app.get("/api/advice")
    async def advice():
        return events.advice(store.current.violence.threshold_pct)

    @app.get("/api/events/{event_id}/clip")
    async def clip(event_id: str):
        path = events.clip_path(event_id)
        if path is None:
            raise HTTPException(404, "Không có clip này")
        return FileResponse(path, media_type="video/mp4")

    @app.patch("/api/events/{event_id}")
    async def mark(event_id: str, m: MarkIn):
        e = await asyncio.to_thread(lambda: events.change(event_id, **m.model_dump(exclude_none=True)))
        if e is None:
            raise HTTPException(404, "Không có sự kiện này")
        return e

    @app.delete("/api/events/{event_id}")
    async def delete(event_id: str):
        if not await asyncio.to_thread(events.delete, event_id):
            raise HTTPException(404, "Không có sự kiện này")
        return {"deleted": event_id}

    @app.post("/api/alerts/open-folder")
    async def open_folder():
        await asyncio.to_thread(os.startfile, events.folder)
        return {"ok": True}

    @app.get("/api/video_feed")
    async def video_feed():
        if len(cast.viewers) >= MAX_VIEWERS:
            raise HTTPException(503, "Đã đủ 3 cửa sổ đang xem")
        return StreamingResponse(cast.mjpeg(), media_type="multipart/x-mixed-replace; boundary=frame")

    @app.websocket("/ws/telemetry")
    async def telemetry(ws: WebSocket):
        await ws.accept()
        me = _Client()
        cast.clients.add(me)

        async def sender():
            while True:
                await me.wake.wait()
                me.wake.clear()
                while me.events:
                    await ws.send_text(me.events.popleft())
                if me.latest is not None:
                    text, me.latest = me.latest, None
                    await ws.send_text(text)

        task = asyncio.create_task(sender())
        try:
            while True:
                try:
                    msg = json.loads(await ws.receive_text())
                except ValueError:
                    continue
                if isinstance(msg, dict) and msg.get("audio_ready") is True:
                    cast.audio_ok = time.monotonic()
        except WebSocketDisconnect:
            pass
        finally:
            cast.clients.discard(me)
            task.cancel()

    app.mount("/", StaticFiles(directory=WEB, html=True))
    app.add_middleware(Guard, port=port)
    return app
