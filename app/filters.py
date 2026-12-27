"""Bộ lọc khung xương: One-Euro, thước đo thân, sửa lật trái/phải."""
from __future__ import annotations

import math
from collections import deque

import numpy as np

from app.types import L_HIP, L_SHO, MIN_CONF, NOSE, R_HIP, R_SHO


class OneEuro:
    """One-Euro cho nhiều khớp cùng lúc; mỗi khớp có đồng hồ riêng vì có thể mất dấu từng lúc."""

    def __init__(self, joints: int, min_cutoff: float, beta: float, d_cutoff: float):
        self.mc, self.beta, self.dc = min_cutoff, beta, d_cutoff
        self.x = np.zeros((joints, 2))
        self.dx = np.zeros((joints, 2))
        self.t = np.zeros(joints)
        self.live = np.zeros(joints, bool)

    def reset(self) -> None:
        self.live[:] = False

    def __call__(self, x: np.ndarray, t: float, ok: np.ndarray) -> np.ndarray:
        """Cập nhật các khớp có ok=True, trả về vị trí đã lọc của mọi khớp."""
        dt = np.maximum(t - self.t, 1e-3)
        diff = x - self.x
        d_rate = 1.0 / (1.0 + 1.0 / (2 * math.pi * self.dc * dt))
        dx = self.dx + d_rate[:, None] * (diff / dt[:, None] - self.dx)
        cutoff = self.mc + self.beta * np.sqrt((dx * dx).sum(1))
        rate = 1.0 / (1.0 + 1.0 / (2 * math.pi * cutoff * dt))
        run = (ok & self.live)[:, None]
        new = (ok & ~self.live)[:, None]
        self.x = np.where(run, self.x + rate[:, None] * diff, np.where(new, x, self.x))
        self.dx = np.where(run, dx, np.where(new, 0.0, self.dx))
        self.t = np.where(ok, t, self.t)
        self.live |= ok
        return self.x


def _mid(q: np.ndarray, a: int, b: int) -> np.ndarray:
    """Trung điểm hai khớp. Một khớp mờ vẫn được tính, vì bỏ nó đi làm tâm thân nhảy ngang."""
    return (q[a] + q[b]) * 0.5


class BodyRuler:
    """Chiều dài thân L: phân vị 80 trong 3 giây, có dự phòng khi không thấy hông."""

    WINDOW = 3.0

    def __init__(self):
        self.hist: deque[tuple[float, float]] = deque()
        self.L = 1.0
        self.shoulder = self.hip = self.center = np.zeros(2)
        self.raw = 1.0
        self.hip_visible = True

    def update(self, t: float, q: np.ndarray, c: np.ndarray) -> float:
        sh, hi = _mid(q, L_SHO, R_SHO), _mid(q, L_HIP, R_HIP)
        raw = math.hypot(*(sh - hi))
        self.hip_visible = max(c[L_HIP], c[R_HIP]) >= MIN_CONF
        if not self.hip_visible:
            raw = max(1.25 * math.hypot(*(q[L_SHO] - q[R_SHO])), 2.1 * math.hypot(*(q[NOSE] - sh)))
            hi = sh + np.array([0.0, self.L if len(self.hist) > 5 else raw])
        self.hist.append((t, raw))
        while t - self.hist[0][0] > self.WINDOW:
            self.hist.popleft()
        v = sorted(x for _, x in self.hist)
        pos = 0.8 * (len(v) - 1)
        i = int(pos)
        self.L = max(v[i] + (v[min(i + 1, len(v) - 1)] - v[i]) * (pos - i), 1e-3)
        self.raw, self.shoulder, self.hip, self.center = raw, sh, hi, (sh + hi) * 0.5
        return self.L


def unflip(rel: np.ndarray, conf: np.ndarray, q: np.ndarray, prev: np.ndarray, live: np.ndarray) -> None:
    """Tráo lại các cặp khớp trái/phải bị mô hình gán lộn. Mảng xếp theo cặp: (0,1), (2,3)...; sửa tại chỗ."""
    n = len(rel) // 2
    a, h = rel.reshape(n, 2, 2), prev.reshape(n, 2, 2)
    keep = np.sqrt(((a - h) ** 2).sum(2)).sum(1)
    swap = np.sqrt(((a[:, ::-1] - h) ** 2).sum(2)).sum(1)
    bad = (swap < 0.5 * keep) & (keep > 0.5) & live.reshape(n, 2).all(1)
    for k in np.flatnonzero(bad):
        i, j = 2 * k, 2 * k + 1
        for m in (rel, conf, q):
            m[[i, j]] = m[[j, i]]


class DisplaySmoother:
    """Làm mượt khung xương để vẽ, tách khỏi bộ lọc chấm điểm."""

    def __init__(self):
        self._f: dict[int, tuple[OneEuro, list[float]]] = {}

    def reset(self) -> None:
        self._f.clear()

    def __call__(self, pid: int, t: float, q: np.ndarray, conf: np.ndarray) -> np.ndarray:
        f, seen = self._f.setdefault(pid, (OneEuro(17, 1.2, 0.3, 1.0), [t]))
        if t - seen[0] > 0.5:
            f.reset()
        seen[0] = t
        L = max(math.hypot(*(q[L_SHO] + q[R_SHO] - q[L_HIP] - q[R_HIP])) / 2, 1.0)
        ok = conf >= 0.05
        # beta tính theo L/s nên lọc trên toạ độ chia L; L đổi từng khung nên lưu trạng thái bằng pixel.
        f.beta = 0.3 / L
        out = np.where(ok[:, None], f(q.astype(float), t, ok), q)
        for k in [k for k, (_, s) in self._f.items() if t - s[0] > 5]:
            del self._f[k]
        return out.astype(np.float32)
