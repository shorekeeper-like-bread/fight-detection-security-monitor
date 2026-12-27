"""Đồ giả dùng chung cho test: mô hình pose giả, máy chủ MJPEG giả, nơi nhận kết quả."""
from __future__ import annotations

import base64
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np

from tests import synth


class FakePose:
    """Trả khung xương của cảnh đấm nhau F01 theo giờ thật, không nhìn vào ảnh."""

    device_name, note = "giả", ""

    def __init__(self, fight=True, width=1280, height=720):
        rng = np.random.default_rng(5)
        tracks, _ = synth.make_scene("F01", rng)
        a = int(2.2 * synth.HZ) if fight else 0
        b = int(7.4 * synth.HZ) if fight else int(1.8 * synth.HZ)
        self.tracks = [k[a:b] for k in tracks]
        self.t0 = time.perf_counter()
        self.origin = (width * 0.4, height * 0.5)
        self.fail = False
        self.seen: list[int] = []

    def warmup(self, w, h):
        pass

    def reset(self):
        pass

    def track(self, frame):
        self.seen.append(int(frame.max()))
        if self.fail:
            raise RuntimeError("cố ý hỏng")
        n = len(self.tracks[0])
        i = int((time.perf_counter() - self.t0) * synth.HZ) % (2 * n)
        i = i if i < n else 2 * n - 1 - i  # chạy tới rồi chạy lùi để không bị nhảy hình
        return [synth.detection(k + 1, q[i], np.full(17, 0.9), self.origin) for k, q in enumerate(self.tracks)]


class ListSink:
    def __init__(self):
        self.frames, self.data = [], []

    def frame(self, f):
        self.frames.append((f.mode, f.bgr))
        del self.frames[:-50]

    def telemetry(self, d):
        self.data.append(d)


class FakeCamera:
    """Máy chủ MJPEG kiểu IP Webcam. mute=True thì giữ kết nối mà không gửi hình."""

    def __init__(self, fps=30, size=(640, 480), auth: str | None = None, noise=False, port=0):
        self.mute, self.fps, self.count = False, fps, 0
        rng = np.random.default_rng(1)
        imgs = [rng.integers(0, 256, (size[1], size[0], 3), np.uint8) if noise
                else np.full((size[1], size[0], 3), 40 + 30 * i, np.uint8) for i in range(6)]
        jpgs = [cv2.imencode(".jpg", im)[1].tobytes() for im in imgs]
        cam = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                want = auth and "Basic " + base64.b64encode(auth.encode()).decode()
                if want and self.headers.get("Authorization") != want:
                    self.send_response(401)
                    self.send_header("WWW-Authenticate", 'Basic realm="cam"')
                    self.end_headers()
                    return
                if self.path != "/video":
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=xx")
                self.end_headers()
                try:
                    while not cam.closed.wait(1 / cam.fps):
                        if cam.mute:
                            continue
                        j = jpgs[cam.count % len(jpgs)]
                        cam.count += 1
                        self.wfile.write(b"--xx\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(j)
                                         + j + b"\r\n")
                except OSError:
                    pass

        self.closed = threading.Event()
        self.server = ThreadingHTTPServer(("127.0.0.1", port), H)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/video"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.closed.set()
        self.server.shutdown()
        self.server.server_close()


def wait_for(cond, timeout=10.0):
    """Chờ tới khi cond() đúng, trả số giây đã chờ."""
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < timeout:
        if cond():
            return time.perf_counter() - t0
        time.sleep(0.02)
    raise AssertionError(f"Quá {timeout} giây mà chưa xảy ra")


def make_video(path, seconds=2.0, fps=20, size=(320, 240)):
    import imageio_ffmpeg
    w = imageio_ffmpeg.write_frames(str(path), size, fps=fps, macro_block_size=None, ffmpeg_log_level="error")
    w.send(None)
    for i in range(int(seconds * fps)):
        w.send(np.full((size[1], size[0], 3), 30 + i * 3 % 200, np.uint8).tobytes())
    w.close()
    return str(path)
