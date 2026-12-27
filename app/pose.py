"""YOLO11-Pose và ByteTrack: ảnh gốc vào, khung xương ra."""
from __future__ import annotations

import logging
import time
from pathlib import Path

import cv2
import numpy as np

from app.config import CONFIG_DIR, MODELS_DIR, Model
from app.identity import RawDetection

log = logging.getLogger("pose")

TRACKER = CONFIG_DIR / "bytetrack.yaml"
MIN_CPU_FPS = 12


def pick_device() -> tuple[str, bool, str]:
    """Trả (thiết bị, dùng FP16 hay không, tên). Thử phép tính thật vì is_available() có thể nói sai."""
    import torch
    if torch.cuda.is_available():
        name = torch.cuda.get_device_name(0)
        for half in (True, False):
            try:
                kind = torch.float16 if half else torch.float32
                x = torch.randn(1, 3, 64, 64, device="cuda", dtype=kind)
                y = torch.nn.functional.conv2d(x, torch.randn(8, 3, 3, 3, device="cuda", dtype=kind))
                if bool(torch.isfinite(y).all()):
                    return "cuda:0", half, name
            except RuntimeError as e:
                log.warning("GPU không chạy được: %s", e)
                break
    return "cpu", False, "CPU"


def check_hash(path: Path) -> None:
    """File .pt là pickle, nạp là chạy mã bên trong, nên phải khớp SHA-256 đã biết trước."""
    import hashlib
    known = {}
    for line in (MODELS_DIR / "SHA256SUMS.txt").read_text("utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            digest, name = line.split()
            known[name.lstrip("*")] = digest.lower()
    if not path.is_file():
        raise FileNotFoundError(f"Thiếu mô hình {path.name}. Chạy lại setup.bat.")
    if known.get(path.name) != hashlib.sha256(path.read_bytes()).hexdigest():
        raise ValueError(f"Mô hình {path.name} không khớp mã kiểm tra. Xoá file đó rồi chạy lại setup.bat.")


class PoseEstimator:
    def __init__(self, cfg: Model):
        self.cfg = cfg
        self.device, self.half, self.device_name = pick_device()
        self.note = ""
        self._warm: set[tuple] = set()
        self._load(cfg.weights)
        if self.device == "cpu" and cfg.weights != cfg.cpu_fallback:
            fps = self._measure()
            if fps < MIN_CPU_FPS:
                self._load(cfg.cpu_fallback)
                self.note = "Máy chạy bằng CPU nên đã đổi sang mô hình nhẹ hơn."

    def _load(self, name: str) -> None:
        from ultralytics import YOLO, settings
        settings.update({"sync": False})
        path = MODELS_DIR / name
        check_hash(path)
        self._model = YOLO(str(path), task="pose")
        self.name = name
        self._args = dict(tracker=str(TRACKER), conf=self.cfg.conf, iou=self.cfg.iou, max_det=self.cfg.max_det,
                          device=self.device, imgsz=self.cfg.imgsz_cpu if self.device == "cpu" else self.cfg.imgsz_gpu,
                          persist=True, save=False, show=False, verbose=False)
        if self.half:
            self._args["quantize"] = 16
        self._warm.clear()
        self.warmup(640, 480)
        log.info("Đã nạp %s trên %s", name, self.device_name)

    def _measure(self) -> float:
        img = np.zeros((720, 1280, 3), np.uint8)
        self.warmup(1280, 720)
        t0 = time.perf_counter()
        for _ in range(10):
            self.track(img)
        self.reset()
        return 10 / (time.perf_counter() - t0)

    def warmup(self, width: int, height: int) -> bool:
        """Lần chạy đầu với một kích thước mới tốn khoảng 2 giây, nên chạy trước bằng khung trống.
        Trả True nếu vừa phải làm nóng."""
        if (width, height) in self._warm:
            return False
        img = np.zeros((height, width, 3), np.uint8)
        for _ in range(3):
            self.track(img)
        self.reset()
        self._warm.add((width, height))
        return True

    def reset(self) -> None:
        p = self._model.predictor
        for tr in getattr(p, "trackers", None) or []:
            tr.reset()

    def track(self, frame: np.ndarray) -> list[RawDetection]:
        r = self._model.track(frame, **self._args)[0]
        try:
            if r.boxes is None or r.boxes.id is None or r.keypoints is None:
                return []
            ids = r.boxes.id.int().cpu().numpy()
            boxes = r.boxes.xyxy.float().cpu().numpy()
            pts = r.keypoints.data.float().cpu().numpy()
            return [RawDetection(int(i), k[:, :2].copy(), k[:, 2].copy(), tuple(map(float, b)))
                    for i, b, k in zip(ids, boxes, pts) if np.isfinite(k).all()]
        finally:
            r.orig_img = None  # không giữ tham chiếu nào tới ảnh gốc
            p = self._model.predictor
            p.batch = p.results = None
            p.dataset = None


def look_upside_down(pose, frame: np.ndarray) -> list[RawDetection]:
    """Chạy mô hình trên hình lật 180 độ. Làm mất ID đang theo dõi, nên chỉ gọi khi trong hình chưa có ai đứng."""
    img = cv2.rotate(frame, cv2.ROTATE_180)
    try:
        pose.reset()
        return pose.track(img)
    finally:
        pose.reset()
        img.fill(0)
