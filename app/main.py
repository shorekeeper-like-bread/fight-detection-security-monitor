"""Điểm khởi động: chọn cổng, bật máy chủ, mở trình duyệt, tắt sạch."""
from __future__ import annotations

import argparse
import ctypes
import json
import logging
import re
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from logging.handlers import RotatingFileHandler

import uvicorn

from app.analyzers.registry import AnalyzerHub
from app.config import LOGS_DIR, SettingsStore
from app.events import EventLog
from app.pipeline import Pipeline
from app.server import APP_ID, Broadcaster, create_app
from app.zones import ZoneManager

log = logging.getLogger("main")
SECRET = re.compile(r"(\w+://)[^/@\s]+@")


class _Mask(logging.Formatter):
    """Che tên và mật khẩu nằm trong địa chỉ camera (bất biến B12)."""

    def format(self, record: logging.LogRecord) -> str:
        return SECRET.sub(r"\1***@", super().format(record))


def setup_logging() -> None:
    LOGS_DIR.mkdir(exist_ok=True)
    fmt = _Mask("%(asctime)s %(levelname)s %(name)s: %(message)s")
    file = RotatingFileHandler(LOGS_DIR / "app.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    screen = logging.StreamHandler()
    screen.setLevel(logging.WARNING)
    for h in (file, screen):
        h.setFormatter(fmt)
    logging.basicConfig(level=logging.INFO, handlers=[file, screen], force=True)
    logging.getLogger("uvicorn.access").disabled = True


def is_ours(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1) as r:
            return json.load(r).get("app") == APP_ID
    except (OSError, ValueError, AttributeError):
        return False


def grab_port(first: int) -> socket.socket | int | None:
    """Trả socket đã giữ được cổng, hoặc số cổng nếu chính ứng dụng này đang chạy ở đó."""
    for port in range(first, first + 11):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if sys.platform == "win32":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            s.bind(("127.0.0.1", port))
            return s
        except OSError:
            s.close()
            if is_ours(port):
                return port
    return None


class Server(uvicorn.Server):
    """Báo cho luồng MJPEG dừng ngay khi có Ctrl+C, nếu không nó giữ ứng dụng treo mãi."""

    cast: Broadcaster

    def handle_exit(self, sig, frame) -> None:
        print("\nĐang dừng, ghi nốt clip dở...", flush=True)
        self.cast.close()
        super().handle_exit(sig, frame)


def watch_window_close(server: Server, done: threading.Event):
    """Người dùng hay bấm X ở cửa sổ đen: Windows cho khoảng 5 giây để dọn dẹp."""
    if sys.platform != "win32":
        return None

    @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)
    def handler(kind: int) -> int:
        if kind not in (2, 5, 6):  # đóng cửa sổ, đăng xuất, tắt máy
            return 0
        server.cast.close()
        server.should_exit = True
        done.wait(4.8)
        return 1
    ctypes.windll.kernel32.SetConsoleCtrlHandler(handler, 1)
    return handler


def main() -> int:
    ap = argparse.ArgumentParser(description="Phát hiện ẩu đả và xâm nhập vùng cấm bằng khung xương ẩn danh")
    ap.add_argument("--port", type=int, help="cổng bắt đầu thử, mặc định lấy trong config/settings.json")
    ap.add_argument("--no-browser", action="store_true", help="không tự mở trình duyệt")
    args = ap.parse_args()
    setup_logging()
    store = SettingsStore()

    got = grab_port(args.port or store.current.server.port)
    if got is None:
        print("Các cổng đều bận. Đóng bớt chương trình rồi chạy lại.")
        return 1
    if isinstance(got, int):
        print("Phần mềm đang chạy sẵn, chỉ mở lại trang.")
        if not args.no_browser:
            webbrowser.open(f"http://127.0.0.1:{got}")
        return 0

    port = got.getsockname()[1]
    url = f"http://127.0.0.1:{port}"

    hub = AnalyzerHub()

    def load_pose():
        from app.analyzers.fightnet import load_learned
        from app.pose import PoseEstimator
        hub.learned = load_learned()
        return PoseEstimator(store.current.model)

    cast = Broadcaster()
    pipeline = Pipeline(store, EventLog(), ZoneManager(), cast, load_pose, hub)
    server = Server(uvicorn.Config(create_app(pipeline, cast, port), log_config=None, access_log=False,
                                   timeout_graceful_shutdown=3, ws_ping_interval=20))
    server.cast = cast
    done = threading.Event()
    keep = watch_window_close(server, done)

    def announce():
        while not server.started:
            if server.should_exit:
                return
            time.sleep(0.05)
        print(f"\nPhần mềm đang chạy tại {url}\nGiữ cửa sổ này mở. Muốn tắt: bấm Ctrl+C.", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
    threading.Thread(target=announce, daemon=True).start()
    try:
        server.run(sockets=[got])
    except KeyboardInterrupt:  # uvicorn phát lại Ctrl+C sau khi đã dừng sạch
        pass
    finally:
        done.set()
    del keep
    print("Đã dừng.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
