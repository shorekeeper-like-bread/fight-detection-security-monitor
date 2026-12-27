"""Ép Ultralytics chạy offline trước khi bất kỳ module nào kịp import nó (bất biến B9)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_ultra = ROOT / "config" / "ultralytics"
_ultra.mkdir(parents=True, exist_ok=True)

os.environ["YOLO_OFFLINE"] = "true"
os.environ["YOLO_AUTOINSTALL"] = "false"
os.environ["YOLO_CONFIG_DIR"] = str(_ultra)
os.environ.setdefault("YOLO_VERBOSE", "false")
# OpenCV in cả địa chỉ camera (có thể kèm mật khẩu) khi mở hỏng, nên tắt hẳn log của nó (bất biến B12).
os.environ["OPENCV_LOG_LEVEL"] = "OFF"
os.environ["OPENCV_FFMPEG_LOGLEVEL"] = "-8"
