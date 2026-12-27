"""Cấu hình người dùng: kiểm khoảng giá trị, ghi file nguyên tử."""
from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app import ROOT

log = logging.getLogger("config")

CONFIG_DIR = ROOT / "config"
ALERTS_DIR = ROOT / "alerts"
MODELS_DIR = ROOT / "models"
LOGS_DIR = ROOT / "logs"


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Violence(_Base):
    threshold_pct: float = Field(75, ge=50, le=95)
    speed_sensitivity_pct: float = Field(100, ge=50, le=200)
    proximity_pct: float = Field(100, ge=60, le=160)
    cooldown_s: float = Field(12, ge=0, le=120)
    learned: bool = True  # dùng mô hình học từ video thật, nếu có models/fightnet.pt


class ZoneCfg(_Base):
    dwell_s: float = Field(2.0, ge=0.5, le=10)
    grace_s: float = Field(0.7, ge=0, le=5)
    rearm_s: float = Field(2.0, ge=0, le=30)


class Clip(_Base):
    pre_s: float = Field(5, ge=1, le=10)
    post_s: float = Field(5, ge=1, le=10)
    max_s: float = Field(30, ge=10, le=60)
    fps: int = Field(25, ge=10, le=30)
    crf: int = Field(14, ge=10, le=35)
    keep_days: float = Field(30, ge=1, le=365)
    max_gb: float = Field(2, ge=0.1, le=100)


class Model(_Base):
    weights: str = Field("yolo11s-pose.pt", pattern=r"^[\w.-]+\.pt$")
    cpu_fallback: str = Field("yolo11n-pose.pt", pattern=r"^[\w.-]+\.pt$")
    imgsz_gpu: int = Field(640, ge=320, le=1280, multiple_of=32)
    imgsz_cpu: int = Field(480, ge=320, le=1280, multiple_of=32)
    conf: float = Field(0.10, ge=0.05, le=0.9)
    iou: float = Field(0.70, ge=0.3, le=0.95)
    max_det: int = Field(20, ge=1, le=100)


class Ui(_Base):
    siren: bool = True
    pc_siren_fallback: bool = True
    sharpen: bool = True
    sharpen_pct: float = Field(50, ge=10, le=100)
    last_url: str = Field("", max_length=200, pattern=r"^((https?|rtsp)://[^@?=\s]+)?$")  # không bao giờ chứa mật khẩu
    align_timeout_s: float = Field(180, ge=10, le=600)
    solo_timeout_s: float = Field(600, ge=10, le=3600)


class Server(_Base):
    port: int = Field(8000, ge=1024, le=65535)


class Settings(_Base):
    violence: Violence = Violence()
    zone: ZoneCfg = ZoneCfg()
    clip: Clip = Clip()
    model: Model = Model()
    ui: Ui = Ui()
    server: Server = Server()


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


class SettingsStore:
    """Giữ bản cấu hình hiện hành. Mỗi lần đổi tạo object mới nên luồng khác đọc không cần khoá."""

    def __init__(self, path: Path = CONFIG_DIR / "settings.json"):
        self._path = path
        self._lock = threading.Lock()
        self.current = self._load()

    def _load(self) -> Settings:
        try:
            return Settings.model_validate_json(self._path.read_text("utf-8"))
        except FileNotFoundError:
            s = Settings()
            write_atomic(self._path, s.model_dump_json(indent=2))
            return s
        except (ValidationError, OSError, UnicodeDecodeError) as e:
            log.warning("settings.json hỏng, dùng mặc định: %s", e)
            return Settings()

    def patch(self, changes: dict) -> Settings:
        """Gộp thay đổi một phần; giá trị sai khoảng thì ném ValidationError và giữ nguyên bản cũ."""
        with self._lock:
            data = self.current.model_dump()
            for section, values in changes.items():
                if isinstance(values, dict) and isinstance(data.get(section), dict):
                    data[section].update(values)
                else:
                    data[section] = values
            new = Settings.model_validate(data)
            write_atomic(self._path, new.model_dump_json(indent=2))
            self.current = new
            return new

    def reset_sliders(self) -> Settings:
        d = Settings()
        return self.patch({"violence": d.violence.model_dump(), "zone": d.zone.model_dump(),
                           "ui": {"siren": d.ui.siren, "sharpen": d.ui.sharpen,
                                  "sharpen_pct": d.ui.sharpen_pct}})


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text("utf-8"))
    except FileNotFoundError:
        return default
    except (ValueError, OSError) as e:
        log.warning("Không đọc được %s: %s", path.name, e)
        return default
