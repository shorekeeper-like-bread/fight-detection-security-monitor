"""Vùng cấm ảo: đa giác chuẩn hoá 0-1, đếm thời gian lảng vảng theo ID logic."""
from __future__ import annotations

import hashlib
import json
import math
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import cv2
import numpy as np

from app.config import CONFIG_DIR, ZoneCfg, read_json, write_atomic
from app.types import L_ANK, L_HIP, MIN_CONF, R_ANK, R_HIP, PersonPose, SkeletonPacket, ZoneState

MAX_ZONES = 8
MIN_AREA = 0.005
MAX_SOURCES = 10


def _cross(o, a, b) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _segments_touch(p1, p2, p3, p4) -> bool:
    d1, d2, d3, d4 = _cross(p3, p4, p1), _cross(p3, p4, p2), _cross(p1, p2, p3), _cross(p1, p2, p4)
    return d1 * d2 < 0 and d3 * d4 < 0


def check_polygon(points) -> list[tuple[float, float]]:
    """Trả đa giác hợp lệ hoặc ném ValueError kèm lý do để hiện cho người dùng."""
    pts = [(float(x), float(y)) for x, y in points]
    if not all(math.isfinite(v) for p in pts for v in p):
        raise ValueError("Toạ độ vùng cấm không hợp lệ")
    pts = [(min(1.0, max(0.0, x)), min(1.0, max(0.0, y))) for x, y in pts]
    if not 3 <= len(pts) <= 40:
        raise ValueError("Vùng cấm cần từ 3 tới 40 đỉnh")
    n = len(pts)
    for i in range(n):
        for j in range(i + 2, n):
            if (i, j) != (0, n - 1) and _segments_touch(pts[i], pts[(i + 1) % n], pts[j], pts[(j + 1) % n]):
                raise ValueError("Các cạnh vùng cấm đang cắt nhau, hãy vẽ lại")
    area = abs(sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))) / 2
    if area < MIN_AREA:
        raise ValueError("Vùng cấm quá nhỏ, hãy vẽ rộng hơn")
    return pts


def turn(points, rotate: int, mirror: bool, back: bool = False):
    """Đổi toạ độ từ hình gốc sang hình đã xoay (thuận kim đồng hồ) rồi lật; back=True là chiều ngược."""
    out = []
    for x, y in points:
        if back:
            x = 1 - x if mirror else x
            for _ in range(rotate // 90):
                x, y = y, 1 - x
        else:
            for _ in range(rotate // 90):
                x, y = 1 - y, x
            x = 1 - x if mirror else x
        out.append((x, y))
    return out


def source_key(kind: str, value: str) -> str:
    """Mã băm địa chỉ nguồn, đã bỏ tên đăng nhập và mật khẩu."""
    if kind == "url":
        u = urlsplit(value)
        value = f"{u.scheme}://{u.hostname}:{u.port}{u.path}"
    return hashlib.sha256(f"{kind}|{value}".encode()).hexdigest()[:16]


def test_point(p: PersonPose) -> list[tuple[float, float]]:
    """Cổ chân nhìn thấy được; không thấy cả hai thì trung điểm hông."""
    feet = [tuple(map(float, p.kpts[k])) for k in (L_ANK, R_ANK) if p.conf[k] >= MIN_CONF]
    if feet:
        return feet
    if max(p.conf[L_HIP], p.conf[R_HIP]) >= MIN_CONF:
        return [tuple(map(float, (p.kpts[L_HIP] + p.kpts[R_HIP]) / 2))]
    return []


test_point.__test__ = False  # tên bắt đầu bằng test_ nhưng không phải bài test


@dataclass
class _Live:
    inside: dict[int, list[float]] = field(default_factory=dict)  # id -> [lúc vào, lần cuối còn ở trong]
    fired: bool = False
    empty_since: float = -math.inf


class ZoneManager:
    def __init__(self, path: Path = CONFIG_DIR / "zones.json"):
        self._path = path
        self._lock = threading.RLock()
        self._data = read_json(path, {})
        if not isinstance(self._data, dict) or not isinstance(self._data.get("sources"), dict):
            self._data = {"sources": {}, "recent": None}
        self._key: str | None = None
        self._turn = (0, False)
        self._live: dict[str, _Live] = {}
        self._last_fire: dict[str, float] = {}  # giờ máy: video lặp lại không né được cooldown

    # ---- quản lý vùng ----
    def set_source(self, key: str | None, rotate: int, mirror: bool) -> None:
        with self._lock:
            self._key, self._turn = key, (rotate, mirror)
            self.reset()

    def reset(self) -> None:
        with self._lock:
            self._live = {}

    def list(self) -> list[dict]:
        """Vùng của nguồn đang mở, toạ độ theo hình đang hiển thị."""
        with self._lock:
            src = self._data["sources"].get(self._key or "", [])
            return [{**z, "points": turn(z["points"], *self._turn)} for z in src]

    def previous(self) -> list[dict]:
        """Vùng đã vẽ ở nguồn gần nhất khác, để đề nghị dùng lại khi địa chỉ IP điện thoại đổi."""
        with self._lock:
            k = self._data.get("recent")
            return self._data["sources"].get(k, []) if k and self._key and k != self._key and not self.list() else []

    def save(self, zones: list[dict]) -> list[dict]:
        if len(zones) > MAX_ZONES:
            raise ValueError(f"Tối đa {MAX_ZONES} vùng cấm")
        clean, seen = [], set()
        for n, z in enumerate(zones, 1):
            zid = str(z.get("id") or "")
            if not (zid.isalnum() and len(zid) <= 32) or zid in seen:
                zid = uuid.uuid4().hex[:8]
            seen.add(zid)
            name = " ".join(str(z.get("name") or f"Vùng {n}").split())[:40]
            pts = turn(check_polygon(z["points"]), *self._turn, back=True)
            clean.append({"id": zid, "name": name, "points": [[round(x, 5), round(y, 5)] for x, y in pts]})
        with self._lock:
            if self._key is None:
                raise ValueError("Hãy kết nối nguồn hình trước khi vẽ vùng cấm")
            self._store(clean)
            return self.list()

    def reuse_previous(self) -> list[dict]:
        with self._lock:
            old = self.previous()
            if old and self._key:
                self._store(old)
            return self.list()

    def _store(self, zones: list[dict]) -> None:
        src = self._data["sources"]
        src.pop(self._key, None)
        if zones:
            src[self._key] = zones
            self._data["recent"] = self._key
        while len(src) > MAX_SOURCES:
            src.pop(next(iter(src)))
        write_atomic(self._path, json.dumps(self._data, ensure_ascii=False, indent=1))
        self._live = {k: v for k, v in self._live.items() if any(z["id"] == k for z in zones)}

    # ---- mỗi khung hình ----
    def update(self, pkt: SkeletonPacket, cfg: ZoneCfg, cooldown_s: float) -> tuple[tuple[ZoneState, ...], list[str]]:
        """Trả trạng thái các vùng và danh sách id vùng vừa kích hoạt báo động."""
        t, states, fired = pkt.t_media, [], []
        with self._lock:
            for z in self.list():
                live = self._live.setdefault(z["id"], _Live())
                poly = np.array([[x * pkt.width, y * pkt.height] for x, y in z["points"]], np.float32)
                now_in = {p.track_id for p in pkt.persons if not p.is_ghost
                          and any(cv2.pointPolygonTest(poly, q, False) >= 0 for q in test_point(p))}
                for pid in now_in:
                    live.inside.setdefault(pid, [t, t])[1] = t
                live.inside = {k: v for k, v in live.inside.items() if t - v[1] <= cfg.grace_s}
                dwell = max((v[1] - v[0] for v in live.inside.values()), default=0.0)
                if live.inside:
                    live.empty_since = math.inf
                elif live.empty_since == math.inf:
                    live.empty_since = t
                if live.fired and t - live.empty_since >= cfg.rearm_s:
                    live.fired = False
                if not live.fired and dwell >= cfg.dwell_s and pkt.t_wall - self._last_fire.get(
                        z["id"], -math.inf) >= cooldown_s:
                    live.fired, self._last_fire[z["id"]] = True, pkt.t_wall
                    fired.append(z["id"])
                state = "empty" if not live.inside else "alarm" if live.fired else "occupied"
                states.append(ZoneState(z["id"], z["name"], tuple(map(tuple, z["points"])), state, dwell))
        return tuple(states), fired
