"""Đọc camera Wi-Fi, USB hoặc file video. Là một trong ba module được cầm pixel gốc (bất biến B1)."""
from __future__ import annotations

import base64
import logging
import socket
import ssl
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit

import cv2
import numpy as np

from app.types import VIDEO_TYPES

log = logging.getLogger("capture")
cv2.setLogLevel(0)

TIMEOUT_MS = 3000
RETRY_S = 2.0
KIND_NAMES = {"url": "Camera Wi-Fi", "usb": "Camera USB", "file": "Video"}


class SourceError(ValueError):
    """Lỗi có câu giải thích cho người dùng."""


@dataclass(frozen=True)
class SourceConfig:
    kind: str  # url | usb | file
    value: str
    username: str = ""
    password: str = ""
    rotate: int = 0
    mirror: bool = False

    def __repr__(self) -> str:  # không để mật khẩu lọt vào log
        return f"SourceConfig({self.kind}, rotate={self.rotate}, mirror={self.mirror})"

    @property
    def label(self) -> str:
        if self.kind == "url":
            u = urlsplit(self.value)
            host = f"{u.hostname}:{u.port}" if u.port else u.hostname
            return f"{KIND_NAMES['url']} {host}" + (" (***)" if self.username or self.password else "")
        return f"{KIND_NAMES[self.kind]} {Path(self.value).name if self.kind == 'file' else self.value}"

    def open_url(self) -> str:
        u = urlsplit(self.value)
        if not (self.username or self.password):
            return self.value
        auth = f"{quote(self.username, safe='')}:{quote(self.password, safe='')}@"
        return urlunsplit((u.scheme, auth + u.netloc, u.path, u.query, ""))


def make_source(kind: str, value: str, username: str = "", password: str = "", rotate: int = 0,
                mirror: bool = False) -> SourceConfig:
    """Kiểm dữ liệu người dùng nhập, tách tên và mật khẩu ra khỏi địa chỉ."""
    value = str(value).strip().strip('"')
    if rotate not in (0, 90, 180, 270):
        raise SourceError("Góc xoay phải là 0, 90, 180 hoặc 270")
    if kind == "url":
        if value and "://" not in value:
            value = "http://" + value
        try:
            u = urlsplit(value)
            port, host = u.port, u.hostname
        except ValueError:
            raise SourceError("Địa chỉ camera không đúng dạng") from None
        if u.scheme not in ("http", "https", "rtsp") or not host:
            raise SourceError("Địa chỉ camera phải bắt đầu bằng http://, https:// hoặc rtsp://")
        if u.username or u.password:
            username, password = username or unquote(u.username or ""), password or unquote(u.password or "")
        host = f"[{host}]" if ":" in host else host
        value = urlunsplit((u.scheme, f"{host}:{port}" if port else host, u.path or "/", u.query, ""))
    elif kind == "usb":
        if not value.isdigit() or int(value) > 20:
            raise SourceError("Số thứ tự camera USB không đúng")
        username = password = ""
    elif kind == "file":
        username = password = ""
        p = Path(value)
        if p.suffix.lower() not in VIDEO_TYPES:
            raise SourceError("Chỉ nhận video " + ", ".join(VIDEO_TYPES))
        if not p.is_file():
            raise SourceError("Không tìm thấy file video này")
    else:
        raise SourceError("Loại nguồn hình không đúng")
    return SourceConfig(kind, value, username, password, rotate, mirror)


def _endpoint(src: SourceConfig) -> tuple[str, int]:
    u = urlsplit(src.value)
    return u.hostname, u.port or {"http": 80, "https": 443, "rtsp": 554}[u.scheme]


def knock(src: SourceConfig) -> str | None:
    """Thử nối tới camera tối đa 3 giây. Trả câu giải thích nếu không tới được."""
    try:
        socket.create_connection(_endpoint(src), TIMEOUT_MS / 1000).close()
        return None
    except ConnectionRefusedError:
        return "Điện thoại từ chối kết nối. Mở app camera rồi bấm Start server, và kiểm lại số cổng."
    except socket.gaierror:
        return "Không tìm thấy địa chỉ này. Kiểm lại dãy số IP đang hiện trên app camera."
    except OSError:
        return ("Không tới được điện thoại. Kiểm hai máy cùng một Wi-Fi; Wi-Fi khách hay chặn các máy thấy nhau, "
                "khi đó hãy dùng mạng khác hoặc cáp USB.")


def ask_http(src: SourceConfig) -> str:
    """Sau khi mở hỏng, hỏi máy chủ một câu HTTP để biết vì sao."""
    u = urlsplit(src.value)
    if u.scheme != "rtsp":
        try:
            s = socket.create_connection(_endpoint(src), 3)
            with s:
                s.settimeout(3)
                if u.scheme == "https":
                    ctx = ssl.create_default_context()
                    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
                    s = ctx.wrap_socket(s)
                token = base64.b64encode(f"{src.username}:{src.password}".encode()).decode()
                auth = f"Authorization: Basic {token}\r\n" if src.username or src.password else ""
                path = u.path + (f"?{u.query}" if u.query else "")
                s.sendall(f"GET {path} HTTP/1.1\r\nHost: {u.netloc}\r\n{auth}Connection: close\r\n\r\n".encode())
                code = s.recv(64).split(b" ")[1][:3]
            if code in (b"401", b"403"):
                return "Camera đòi mật khẩu hoặc mật khẩu chưa đúng. Nhập lại hai ô tên đăng nhập và mật khẩu."
            if code == b"404":
                return "Tới được điện thoại nhưng sai phần đuôi địa chỉ. IP Webcam và DroidCam đều dùng /video ở cuối."
        except (OSError, IndexError):
            pass
        return "Tới được điện thoại nhưng không có hình. Đóng app hoặc trang khác đang xem camera này rồi thử lại."
    return "Tới được camera nhưng không mở được luồng RTSP. Kiểm lại đuôi địa chỉ, tên đăng nhập và mật khẩu."


def orient(src: np.ndarray, dst: np.ndarray, rotate: int, mirror: bool) -> None:
    """Xoay thuận kim đồng hồ rồi lật ngang, ghi thẳng vào dst."""
    code = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}.get(rotate)
    if code is None:
        cv2.flip(src, 1, dst) if mirror else np.copyto(dst, src)
        return
    cv2.rotate(src, code, dst)
    if mirror:
        dst[:] = dst[:, ::-1].copy()


def edge_level(bgr: np.ndarray) -> float:
    """Độ gắt của những cạnh rõ nhất trong hình, 0-255. Gần 0 nghĩa là ống kính bị che hoặc tối hẳn."""
    g = cv2.cvtColor(cv2.resize(bgr, (64, 36), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.int16)
    steps = np.concatenate([np.abs(np.diff(g, axis=0)).ravel(), np.abs(np.diff(g, axis=1)).ravel()])
    return float(np.percentile(steps, 99))


@dataclass
class Frame:
    bgr: np.ndarray
    t_media: float
    t_grab: float
    epoch: int  # tăng khi đồng hồ hoặc kích thước khung bị đứt đoạn
    repeat: bool = False  # khung cũ gửi lại khi đang tạm dừng, chỉ để vẽ


class CameraGrabberThread(threading.Thread):
    """Đọc nguồn liên tục, chỉ giữ một khung mới nhất trong kho 3 buffer dùng lại."""

    def __init__(self, src: SourceConfig):
        super().__init__(name="grabber", daemon=True)
        self.src = src
        self.status, self.message = "connecting", ""
        self.paused, self.loop = False, True
        self.fps = 0.0
        self._rotate, self._mirror = src.rotate, src.mirror
        self._cond = threading.Condition()
        self._latest: Frame | None = None
        self._free: list[np.ndarray] = []
        self._raw: np.ndarray | None = None
        self._shape: tuple | None = None
        self._epoch = 0
        self._halt = threading.Event()
        self._restart = self._poke = False

    # ---- phía Pipeline ----
    def take(self, timeout: float) -> Frame | None:
        with self._cond:
            if self._latest is None:
                self._cond.wait(timeout)
            f, self._latest = self._latest, None
            return f

    def release(self, f: Frame) -> None:
        """Xoá trắng khung gốc rồi trả về kho (bất biến B5)."""
        f.bgr.fill(0)
        with self._cond:
            if f.bgr.shape == self._shape and len(self._free) < 3:
                self._free.append(f.bgr)

    # ---- lệnh từ giao diện ----
    def turn(self, rotate: int, mirror: bool) -> None:
        with self._cond:
            if (rotate, mirror) != (self._rotate, self._mirror):
                self._rotate, self._mirror = rotate, mirror
                self._epoch += 1
        self.poke()

    def poke(self) -> None:
        """Đang tạm dừng thì phát lại khung hiện tại, để đổi chế độ hiển thị thấy ngay."""
        self._poke = True

    def playback(self, action: str, value: bool = True) -> None:
        if action == "loop":
            self.loop = value
        elif action == "restart":
            self._restart, self.paused = True, False
        else:
            self.paused = action == "pause"

    def stop(self, timeout: float = 4.0) -> None:
        self._halt.set()
        with self._cond:
            self._drop_latest()
            self._cond.notify_all()
        if self.is_alive():
            self.join(timeout)

    # ---- bên trong ----
    def _drop_latest(self) -> None:
        if self._latest is not None:
            f, self._latest = self._latest, None
            f.bgr.fill(0)
            if f.bgr.shape == self._shape:
                self._free.append(f.bgr)

    def _set(self, status: str, message: str = "") -> None:
        if (status, message) != (self.status, self.message):
            log.info("Nguồn hình (%s): %s", self.src.kind, status)
        self.status, self.message = status, message

    def run(self) -> None:
        try:
            self._run_file() if self.src.kind == "file" else self._run_camera()
        except Exception:
            log.exception("Luồng đọc hình hỏng")
            self._set("error", "Lỗi khi đọc hình. Bấm Dừng rồi Kết nối lại.")
        finally:
            if self._raw is not None:
                self._raw.fill(0)

    def _open(self) -> cv2.VideoCapture:
        limits = [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, TIMEOUT_MS, cv2.CAP_PROP_READ_TIMEOUT_MSEC, TIMEOUT_MS]
        if self.src.kind == "url":
            return cv2.VideoCapture(self.src.open_url(), cv2.CAP_FFMPEG, limits)
        if self.src.kind == "usb":
            cap = cv2.VideoCapture(int(self.src.value), cv2.CAP_DSHOW)
            for prop, v in ((cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG")), (cv2.CAP_PROP_FRAME_WIDTH, 1280),
                            (cv2.CAP_PROP_FRAME_HEIGHT, 720), (cv2.CAP_PROP_FPS, 30)):
                cap.set(prop, v)
            return cap
        return cv2.VideoCapture(self.src.value, cv2.CAP_FFMPEG)

    def _run_camera(self) -> None:
        seen = False
        while not self._halt.is_set():
            why = knock(self.src) if self.src.kind == "url" else None
            if why is None:
                cap = self._open()
                try:
                    n = 0
                    while not self._halt.is_set() and cap.isOpened():
                        ok, img = cap.read(self._raw)
                        if not ok:
                            break
                        now = time.perf_counter()
                        self._publish(img, now, now)
                        n, seen = n + 1, True
                        self._set("live")
                finally:
                    cap.release()
                if n:
                    why = "Mất tín hiệu từ camera."
                elif self.src.kind == "url":
                    why = ask_http(self.src)
                else:
                    why = "Không mở được camera USB. Rút ra cắm lại, đóng Zoom hoặc Camera đang dùng nó."
            if self._halt.is_set():
                break
            self._set("reconnecting" if seen else "connecting", why + " Đang tự thử lại.")
            self._halt.wait(RETRY_S)
        self._set("stopped")

    def _run_file(self) -> None:
        while not self._halt.is_set():
            self._restart = False
            cap = self._open()
            try:
                if not cap.isOpened():
                    self._set("error", "Không đọc được video này. Thử video .mp4 khác.")
                    return
                finished = self._play(cap)
            finally:
                cap.release()
            if self._halt.is_set():
                break
            if finished and not self.loop:
                self._set("ended", "Video đã chạy hết.")
                while not (self._halt.is_set() or self._restart or self.loop):
                    self._halt.wait(0.1)
            with self._cond:
                self._epoch += 1
        self._set("stopped")

    def _play(self, cap) -> bool:
        """Phát theo tốc độ thật; máy chậm thì bỏ khung. Trả True nếu chạy tới hết video."""
        fps = cap.get(cv2.CAP_PROP_FPS)
        fps = self.fps = fps if 1 <= fps <= 240 else 25.0
        zero, i, shown = time.perf_counter(), -1, None
        while not (self._halt.is_set() or self._restart):
            if self.paused and shown is not None:
                stop_at = time.perf_counter()
                while self.paused and not (self._halt.is_set() or self._restart):
                    if self._poke:
                        self._poke = False
                        ok, img = cap.retrieve(self._raw)
                        if ok:
                            self._publish(img, shown, time.perf_counter(), repeat=True)
                    self._halt.wait(0.05)
                zero += time.perf_counter() - stop_at
                continue
            if not cap.grab():
                if i < 0:
                    self._set("error", "Video này không có hình đọc được.")
                    self._halt.wait()
                return True
            i += 1
            wait = zero + i / fps - time.perf_counter()
            if wait > 0:
                self._halt.wait(wait)
            elif wait < -1.5 / fps and shown is not None and time.perf_counter() - self._last_shown < 0.2:
                continue
            ok, img = cap.retrieve(self._raw)
            if not ok:
                continue
            shown, self._last_shown = i / fps, time.perf_counter()
            self._publish(img, shown, self._last_shown)
            self._set("live")
        return False

    def _publish(self, img: np.ndarray, t_media: float, t_grab: float, repeat: bool = False) -> None:
        if img.ndim == 2:
            img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
        with self._cond:
            h, w = img.shape[:2]
            shape = (w, h, 3) if self._rotate in (90, 270) else (h, w, 3)
            if shape != self._shape:
                self._drop_latest()
                self._free = [np.zeros(shape, np.uint8) for _ in range(3)]
                if self._shape is not None:
                    self._epoch += 1
                self._shape = shape
            self._drop_latest()
            buf = self._free.pop() if self._free else np.zeros(shape, np.uint8)
            orient(img, buf, self._rotate, self._mirror)
            img.fill(0)
            self._raw = img
            if self._halt.is_set():
                buf.fill(0)
                return
            self._latest = Frame(buf, t_media, t_grab, self._epoch, repeat)
            self._cond.notify()


def scan_usb(busy: int | None = None, count: int = 6) -> list[dict]:
    """Tìm camera USB ở index 0..5, mỗi index tối đa 3 giây."""
    found = []

    def probe(index: int, out: dict) -> None:
        cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
        if cap.isOpened():
            ok, img = cap.read()
            if ok:
                out.update(width=img.shape[1], height=img.shape[0])
                img.fill(0)
        cap.release()

    for i in range(count):
        if i == busy:
            found.append({"index": i, "in_use": True})
            continue
        out: dict = {}
        th = threading.Thread(target=probe, args=(i, out), daemon=True)
        th.start()
        th.join(3)
        if out:
            found.append({"index": i, "in_use": False, **out})
    return found
