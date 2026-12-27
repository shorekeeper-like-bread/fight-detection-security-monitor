"""Giữ ID logic bằng hình học khung xương. Không dùng đặc trưng ngoại hình (bất biến B10)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from app.filters import BodyRuler
from app.types import PersonPose

GHOST_S = 2.0
GHOST_DIST = 1.7
TELEPORT = 12.0


@dataclass
class RawDetection:
    raw_id: int
    kpts: np.ndarray
    conf: np.ndarray
    box: tuple[float, float, float, float]


@dataclass
class _Track:
    ruler: BodyRuler = field(default_factory=BodyRuler)
    t: float | None = None
    q: np.ndarray | None = None
    conf: np.ndarray | None = None
    box: tuple = (0, 0, 0, 0)
    center: np.ndarray = field(default_factory=lambda: np.zeros(2))
    hip: np.ndarray = field(default_factory=lambda: np.zeros(2))
    vel: np.ndarray = field(default_factory=lambda: np.zeros(2))
    partner: int | None = None
    partner_center: np.ndarray | None = None

    def cost(self, t: float, q: np.ndarray) -> float:
        d = q - (self.q + self.vel * (t - self.t))
        return float(np.sort(np.sqrt((d * d).sum(1)))[8]) / self.ruler.L

    def update(self, t: float, d: RawDetection) -> None:
        q = d.kpts.astype(float)
        L = self.ruler.update(t, q, d.conf)
        c = self.ruler.center
        if self.t is not None and t > self.t:
            v = (c - self.center) / (t - self.t)
            if math.hypot(*v) / L > TELEPORT or t - self.t > 0.5:
                v = np.zeros(2)
            self.vel = 0.5 * self.vel + 0.5 * v
        self.t, self.q, self.conf, self.box = t, q, d.conf, d.box
        self.center, self.hip = c, self.ruler.hip


def drop_duplicates(dets: list[RawDetection]) -> list[RawDetection]:
    """Hai khung xương gần như trùng nhau là một người bị phát hiện hai lần; giữ cái rõ hơn."""
    keep: list[RawDetection] = []
    for d in sorted(dets, key=lambda d: -float(d.conf.mean())):
        L = max(math.hypot(*(d.kpts[5] + d.kpts[6] - d.kpts[11] - d.kpts[12])) / 2, 1.0)
        if all(np.median(np.hypot(*(d.kpts - k.kpts).T)) >= 0.15 * L for k in keep):
            keep.append(d)
    return keep


class IdentityKeeper:
    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self.tracks: dict[int, _Track] = {}
        self._map: dict[int, int] = {}
        self._next = 1

    def update(self, t: float, dets: list[RawDetection]) -> list[PersonPose]:
        cur = self._assign(t, drop_duplicates(dets))
        for pid, d in cur.items():
            self.tracks[pid].update(t, d)
        self._link_partners(cur)
        out = [PersonPose(pid, d.kpts, d.conf, d.box) for pid, d in cur.items()]
        out += self._ghosts(t, cur)
        self._purge(t, cur)
        return out

    def _assign(self, t: float, dets: list[RawDetection]) -> dict[int, RawDetection]:
        cur: dict[int, RawDetection] = {}
        waiting = []
        for d in dets:
            pid = self._map.get(d.raw_id)
            if pid in self.tracks and pid not in cur:
                cur[pid] = d
            else:
                waiting.append(d)
        self._undo_swaps(t, cur)
        for d in waiting:
            pid = self._readopt(t, d, cur)
            if pid is None:
                pid, self._next = self._next, self._next + 1
                self.tracks[pid] = _Track()
            self._map[d.raw_id] = pid
            cur[pid] = d
        return cur

    def _undo_swaps(self, t: float, cur: dict[int, RawDetection]) -> None:
        ids = list(cur)
        for x in range(len(ids)):
            for y in range(x + 1, len(ids)):
                i, j = ids[x], ids[y]
                a, b = self.tracks[i], self.tracks[j]
                reach = 6 * (a.ruler.L + b.ruler.L)
                if abs(a.center[0] - b.center[0]) + abs(a.center[1] - b.center[1]) > reach:
                    continue
                same = a.cost(t, cur[i].kpts) + b.cost(t, cur[j].kpts)
                if same <= 0.25:
                    continue
                if a.cost(t, cur[j].kpts) + b.cost(t, cur[i].kpts) < 0.5 * same:
                    cur[i], cur[j] = cur[j], cur[i]
                    self._map[cur[i].raw_id], self._map[cur[j].raw_id] = i, j

    def _readopt(self, t: float, d: RawDetection, cur: dict) -> int | None:
        r = BodyRuler()
        L = r.update(t, d.kpts.astype(float), d.conf)
        best, best_d = None, math.inf
        for pid, tr in self.tracks.items():
            if pid in cur or t - tr.t > GHOST_S:
                continue
            ref = tr.ruler.L
            dist = math.hypot(*(r.center - tr.center)) / ref
            if dist < 1.0 + 0.8 * (t - tr.t) and min(L, ref) / max(L, ref) > 0.6 and dist < best_d:
                best, best_d = pid, dist
        return best

    def _link_partners(self, cur: dict) -> None:
        """Ghi lại ai đang đứng sát ai, để khi một người bị che thì bóng ma đi theo người còn lại."""
        for i in cur:
            a = self.tracks[i]
            a.partner, near = None, GHOST_DIST
            for j in cur:
                if j == i:
                    continue
                b = self.tracks[j]
                d = math.hypot(*(a.hip - b.hip)) * 2 / (a.ruler.L + b.ruler.L)
                if d <= near:
                    a.partner, a.partner_center, near = j, b.center.copy(), d

    def _ghosts(self, t: float, cur: dict) -> list[PersonPose]:
        out = []
        for pid, g in self.tracks.items():
            if pid in cur or g.partner not in cur or t - g.t > GHOST_S:
                continue
            now = self.tracks[g.partner].center
            off = now - g.partner_center
            g.partner_center = now.copy()
            g.q, g.center, g.hip = g.q + off, g.center + off, g.hip + off
            x, y = float(off[0]), float(off[1])
            g.box = (g.box[0] + x, g.box[1] + y, g.box[2] + x, g.box[3] + y)
            out.append(PersonPose(pid, g.q, g.conf, g.box, is_ghost=True))
        return out

    def _purge(self, t: float, cur: dict) -> None:
        for pid in [p for p, tr in self.tracks.items() if p not in cur and t - tr.t > GHOST_S]:
            del self.tracks[pid]
        self._map = {r: p for r, p in self._map.items() if p in self.tracks}
