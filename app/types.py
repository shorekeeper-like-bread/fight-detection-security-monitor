"""Hợp đồng dữ liệu. Mọi kiểu đi qua bức tường pixel chỉ chứa số, không chứa ảnh (bất biến B1, B2)."""
from __future__ import annotations

import sys
from dataclasses import dataclass, field

import numpy as np

(NOSE, L_EYE, R_EYE, L_EAR, R_EAR, L_SHO, R_SHO, L_ELB, R_ELB, L_WRI, R_WRI,
 L_HIP, R_HIP, L_KNE, R_KNE, L_ANK, R_ANK) = range(17)

VIDEO_TYPES = (".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".3gp")
MIN_CONF = 0.35


def _numbers(name: str, value, shape: tuple[int, ...]) -> np.ndarray:
    a = np.asarray(value)
    if a.shape != shape or a.dtype.kind != "f":
        raise TypeError(f"{name} phải là số thực kích thước {shape}, nhận {a.shape} {a.dtype}")
    a = a.astype(np.float32)
    a.flags.writeable = False
    return a


@dataclass(frozen=True, eq=False, slots=True)
class PersonPose:
    track_id: int
    kpts: np.ndarray
    conf: np.ndarray
    box: tuple[float, float, float, float]
    is_ghost: bool = False

    def __post_init__(self):
        object.__setattr__(self, "track_id", int(self.track_id))
        object.__setattr__(self, "kpts", _numbers("kpts", self.kpts, (17, 2)))
        object.__setattr__(self, "conf", _numbers("conf", self.conf, (17,)))
        box = tuple(float(v) for v in self.box)
        if len(box) != 4:
            raise TypeError("box phải có 4 số")
        object.__setattr__(self, "box", box)


@dataclass(frozen=True, slots=True)
class ZoneState:
    zone_id: str
    name: str
    points: tuple[tuple[float, float], ...]  # toạ độ chuẩn hoá 0-1
    state: str = "empty"  # empty | occupied | alarm
    dwell: float = 0.0


@dataclass(frozen=True, eq=False, slots=True)
class SkeletonPacket:
    t_media: float
    t_wall: float
    width: int
    height: int
    persons: tuple[PersonPose, ...] = ()
    score: float = 0.0
    state: str = "normal"  # normal | watch | alarm
    pairs: tuple[tuple[int, int, float], ...] = ()
    zone_states: tuple[ZoneState, ...] = ()

    def __post_init__(self):
        for name in ("t_media", "t_wall", "score"):
            object.__setattr__(self, name, float(getattr(self, name)))
        for name in ("width", "height"):
            object.__setattr__(self, name, int(getattr(self, name)))
        if not isinstance(self.state, str):
            raise TypeError("state phải là chuỗi")
        for name, kind in (("persons", PersonPose), ("zone_states", ZoneState)):
            items = tuple(getattr(self, name))
            if not all(isinstance(x, kind) for x in items):
                raise TypeError(f"{name} chỉ nhận {kind.__name__}")
            object.__setattr__(self, name, items)
        object.__setattr__(self, "pairs", tuple((int(a), int(b), float(s)) for a, b, s in self.pairs))


@dataclass(frozen=True, eq=False, slots=True)
class AnalyzerOutput:
    score: float
    pairs: tuple[tuple[int, int, float], ...] = ()
    features: dict = field(default_factory=dict)  # id -> {"speed": 6 số L/s, "accel": 6 số L/s²}
    latency_ms: float = 0.0


@dataclass(slots=True)
class AlertEvent:
    id: str
    type: str  # fight | zone | lost (mất tín hiệu) | cover (ống kính bị che)
    started_at: float
    ended_at: float | None = None
    peak_score: float = 0.0
    zone_name: str = ""
    is_test: bool = False
    pinned: bool = False
    clip_status: str = "recording"  # recording | ready | failed | none (loại không có clip)
    clip_id: str = ""  # hai sự kiện cùng lúc dùng chung một clip
    wrong: bool = False  # người dùng đánh dấu là báo nhầm


_SAFE_MAKERS = {"app.render", "app.privacy"}


@dataclass(frozen=True, eq=False)
class SafeFrame:
    """Khung hình đã ẩn danh. Chỉ render.py và privacy.py tạo được (bất biến B7)."""
    bgr: np.ndarray
    mode: str

    def __post_init__(self):
        maker = sys._getframe(2).f_globals.get("__name__")
        if maker not in _SAFE_MAKERS:
            raise PermissionError(f"{maker} không được tạo SafeFrame")
