"""Chấm điểm ẩu đả bằng động năng khớp chuẩn hoá. Công thức và lý do: docs/MASTER_PROMPT.md, Mục 7."""
from __future__ import annotations

import math
import time
from collections import deque

import numpy as np

from app.analyzers.base import ViolenceAnomalyAnalyzer
from app.filters import BodyRuler, OneEuro, unflip
from app.types import (L_ANK, L_ELB, L_HIP, L_KNE, L_SHO, L_WRI, MIN_CONF, NOSE, R_ANK, R_ELB, R_HIP, R_KNE,
                       R_SHO, R_WRI, AnalyzerOutput, SkeletonPacket)

# Khớp theo cặp trái/phải: cổ tay, khuỷu, cổ chân, gối. Chi: tay trái, tay phải, chân trái, chân phải.
JOINTS = [L_WRI, R_WRI, L_ELB, R_ELB, L_ANK, R_ANK, L_KNE, R_KNE]
TIP, MIDDLE = [0, 1, 4, 5], [2, 3, 6, 7]
TIP_KP = [L_WRI, R_WRI, L_ANK, R_ANK]
MID_KP = [L_ELB, R_ELB, L_KNE, R_KNE]
ROOT_KP = [L_SHO, R_SHO, L_HIP, R_HIP]
BONE_MAX = np.array([0.85, 0.85, 1.25, 1.25])
TIP_EXTEND = np.array([0.30, 0.30, 0.25, 0.25])[:, None]
FEATURE_JOINTS = 6  # cổ tay, khuỷu, cổ chân

V0, V1 = (4.0, 4.0, 6.0, 6.0), (8.0, 8.0, 10.5, 10.5)
HOLD_S = 0.25
MIN_AGE_S = 1.0
WINDOW_S, NEED_S = 1.5, 0.5
GAP = (0.15, 0.60)
EVIDENCE = (0.15, 0.55)
DEPTH = (0.55, 0.75)
CLINCH, AGITATION, SHOVE = (1.05, 1.60), (2.6, 5.2), (0.45, 1.10)
MIRROR, SYNC = (0.25, 0.50), (0.45, 0.70)
RISE_S, FALL_S = 0.12, 0.90
TELEPORT = 12.0
SETTLE_S, BACK_S, HIDDEN_S, GROWTH, HOP_S = 0.25, 0.07, 0.12, 1.35, 0.15  # chờ khung xương ổn định sau khi bị che hoặc nhảy sang người khác
CLEAR = (0.2, 0.6)  # độ rõ của đầu chi
MAX_PERSONS = 8
MIN_TORSO_PX = 30.0
SYNC_STEP, SYNC_LEN, SYNC_LAGS = 0.05, 41, 5


def smooth(x: float, a: float, b: float) -> float:
    u = min(1.0, max(0.0, (x - a) / (b - a)))
    return u * u * (3 - 2 * u)


def smooth_arr(x: np.ndarray, a: float, b: float) -> np.ndarray:
    u = np.clip((x - a) / (b - a), 0, 1)
    return u * u * (3 - 2 * u)


def trim(d: deque, t: float, span: float) -> None:
    while d and t - d[0][0] > span:
        d.popleft()


def rms(d: deque) -> float:
    return math.sqrt(sum(x[1] * x[1] for x in d) / len(d)) if d else 0.0


class _Body:
    """Trạng thái chuyển động của một người."""

    def __init__(self, t: float):
        self.born = t
        self.t: float | None = None
        self.ruler = BodyRuler()
        self.L = 1.0
        self.filt = OneEuro(8, 3.5, 1.0, 2.0)
        self.hist: deque = deque()
        self.muted = -math.inf
        self.reset_at = -math.inf
        self.unsure = -math.inf
        self.center = self.sh = self.hip = self.head = np.zeros(2)
        self.width: deque = deque()
        self.k = 1.0
        self.hands: deque = deque()
        self.agit: deque = deque()
        self.upper: deque = deque()
        self.path: deque = deque()
        self.agitation = 0.0
        self.drift = np.zeros(2)
        self.angle = 0.0
        self.energy = [0.0] * 4
        self.vel = np.zeros((4, 2))
        self.tip = np.zeros((4, 2))
        self.tip_ok = np.zeros(4, bool)
        self.speed = np.zeros(FEATURE_JOINTS)
        self.accel = np.zeros(FEATURE_JOINTS)

    def update(self, t: float, kpts: np.ndarray, conf: np.ndarray, sens: float, step: float = 0.0) -> None:
        """step: khoảng cách từ khung hình trước, để phân biệt người bị che với máy chạy chậm."""
        q = kpts.astype(float)
        c = conf.astype(float)
        known, old_L, old_raw = len(self.ruler.hist) > 5, self.L, self.ruler.raw
        L = self.L = self.ruler.update(t, q, c)
        sh, hip, center = self.ruler.shoulder, self.ruler.hip, self.ruler.center
        dt = t - self.t if self.t is not None else 0.0
        if dt > 0.5 or (dt > 0 and math.hypot(*(center - self.center)) / dt / L > TELEPORT):
            self._restart(t, 0.15)
        # Thân người thật không dài ra 35% trong chớp mắt: đó là khung xương nhảy sang người khác.
        raw = self.ruler.raw
        jumped = known and self.ruler.hip_visible and (
            raw > GROWTH * old_L or (dt <= HOP_S and max(raw, old_raw) > GROWTH * min(raw, old_raw)))
        if jumped:
            self._restart(t, SETTLE_S)
            self.unsure = t + SETTLE_S
        elif dt > max(HIDDEN_S, 1.8 * step):
            self._restart(t, BACK_S)
        elif t < self.muted:
            self._forget()  # vị trí đọc trong lúc chờ có thể sai, đừng tính vận tốc từ đó

        px, cj = q[JOINTS], c[JOINTS]
        rel = (px - center) / L
        unflip(rel, cj, px, self.filt.x, self.filt.live)
        ok = cj >= MIN_CONF
        bone = rel[TIP] - rel[MIDDLE]
        ok[TIP] &= np.sqrt((bone * bone).sum(1)) <= BONE_MAX
        vel, has = self._velocity(t, self.filt(rel, t, ok), ok)
        self._features(vel, has, dt)

        self.width.append((t, math.hypot(*(q[L_SHO] - q[R_SHO])) / L))
        trim(self.width, t, 0.6)
        w = sorted(x for _, x in self.width)
        s = (w[(len(w) - 1) // 2] + w[len(w) // 2]) / 2
        self.k = 1 / max(math.sqrt(max(0.0, 1 - min(1.0, s / 0.9) ** 2)), 0.7)

        self._limbs(t, vel, has, cj, sens)
        tips, mids, roots = px[TIP], px[MIDDLE], q[ROOT_KP]
        tip_seen, mid_seen = ok[TIP], ok[MIDDLE]
        self.tip = np.where(tip_seen[:, None], tips + TIP_EXTEND * (tips - mids), mids + 0.8 * (mids - roots))
        self.tip_ok = tip_seen | mid_seen
        sep = math.hypot(*(rel[0] - rel[1])) if ok[0] and ok[1] else None
        (lx, ly), (rx, ry) = self.vel[0], self.vel[1]
        self.hands.append((t, ly, ry, ry * ly - rx * lx, 0.5 * (lx * lx + ly * ly + rx * rx + ry * ry), sep))
        trim(self.hands, t, 2.0)

        self.head = q[NOSE] if c[NOSE] > 0.3 else sh + (sh - hip) * 0.42
        self.upper.append((t, (sh[0] + self.head[0]) / 2))
        trim(self.upper, t, 1.6)
        self.path.append((t, center))
        trim(self.path, t, 0.4)
        self.drift = np.zeros(2)
        if t >= self.muted:
            for t0, c0 in reversed(self.path):
                if t - t0 > 0.3:
                    break
                if t - t0 >= 0.1:
                    self.drift = (center - c0) / (t - t0)
                    break
        self.angle = math.degrees(math.acos(max(-1.0, min(1.0, (hip - sh)[1] / max(math.hypot(*(hip - sh)), 1e-6)))))
        self.center, self.sh, self.hip, self.t = center, sh, hip, t

    def _restart(self, t: float, wait: float) -> None:
        """Bỏ chuyển động cũ và chưa chấm người này trong `wait` giây."""
        self._forget()
        self.muted, self.reset_at = t + wait, t

    def _forget(self) -> None:
        self.filt.reset()
        for d in (self.hist, self.upper, self.path):
            d.clear()

    def _velocity(self, t: float, x: np.ndarray, ok: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Vận tốc so với mẫu gần nhất có tuổi 0.055-0.25 giây, riêng từng khớp."""
        vel, has = np.zeros((8, 2)), np.zeros(8, bool)
        for t0, x0, ok0 in reversed(self.hist):
            age = t - t0
            if age < 0.055:
                continue
            if age > 0.25:
                break
            new = ok & ok0 & ~has
            if new.any():
                vel[new] = (x[new] - x0[new]) / age
                has |= new
            if (has | ~ok).all():
                break
        self.hist.append((t, x, ok))
        trim(self.hist, t, 0.4)
        return vel, has

    def _features(self, vel: np.ndarray, has: np.ndarray, dt: float) -> None:
        speed = np.where(has[:FEATURE_JOINTS], np.hypot(vel[:FEATURE_JOINTS, 0], vel[:FEATURE_JOINTS, 1]), 0.0)
        self.accel = (speed - self.speed) / dt if dt > 0 else np.zeros(FEATURE_JOINTS)
        self.speed = speed

    def _limbs(self, t: float, vel: np.ndarray, has: np.ndarray, conf: np.ndarray, sens: float) -> None:
        pace = []
        self.vel = np.zeros((4, 2))
        for n in range(4):
            tip, mid = TIP[n], MIDDLE[n]
            if has[tip]:
                u = vel[tip]
            elif has[mid]:
                u = 1.7 * vel[mid]
            else:
                self.energy[n] = 0.0
                pace.append(0.0)
                continue
            ux, uy = float(u[0]), float(u[1])
            self.vel[n] = ux, uy
            m = 0.0 if t < self.muted else math.hypot(ux, uy)
            v = math.hypot(ux * self.k, uy) if m else 0.0
            v0, v1 = V0[n] / sens, V1[n] / sens
            e = min(1.0, max(0.0, (v * v - v0 * v0) / (v1 * v1 - v0 * v0)))
            if has[tip] and has[mid] and math.hypot(*vel[mid]) < 0.12 * m:
                e *= 0.4
            if has[tip]:
                e *= smooth(conf[tip], *CLEAR)
            self.energy[n] = e
            pace.append(m if n < 2 else 0.7 * m)
        pace.sort()
        self.agit.append((t, (pace[-1] + pace[-2]) / 2))
        trim(self.agit, t, 0.8)
        self.agitation = rms(self.agit) if t - self.agit[0][0] > 0.35 else 0.0

    def mirror(self, t: float) -> float:
        """Mức đối xứng gương của hai tay trong 1 giây: gần 1 khi bật nhảy dang tay, gần 0 khi đánh."""
        num = den = sep = 0.0
        n = n_sep = 0
        first = t
        for t0, _, _, cross, energy, gap in reversed(self.hands):
            if t - t0 > 1.0:
                break
            num, den, n, first = num + cross, den + energy, n + 1, t0
            if gap is not None:
                sep, n_sep = sep + gap, n_sep + 1
        if n < 5 or t - first < 0.5 or den / n < 4.0 or not n_sep or sep / n_sep < 0.8:
            return 0.0
        return num / den

    def beat(self, t: float) -> tuple[np.ndarray, int] | None:
        """Vận tốc dọc [cao, thấp] của hai tay, lấy mẫu đều 2 giây gần nhất; kèm số mẫu hợp lệ tính từ cuối."""
        if len(self.hands) < 6 or t - self.hands[0][0] < 0.8:
            return None
        ts, left, right = np.array([h[:3] for h in self.hands]).T
        grid = t - SYNC_STEP * np.arange(SYNC_LEN)[::-1]
        a, b = np.interp(grid, ts, left), np.interp(grid, ts, right)
        n = min(SYNC_LEN, int((t - ts[0]) / SYNC_STEP + 1e-6) + 1)
        return np.stack([np.maximum(a, b), np.minimum(a, b)]), n


def sync_score(x: np.ndarray, y: np.ndarray) -> float:
    """Tương quan Pearson lớn nhất của hai chuỗi (2, n) trong khoảng lệch ±0.25 giây."""
    if min((x * x).sum(0).mean(), (y * y).sum(0).mean()) < 4.0:
        return 0.0
    n = x.shape[1]
    lags = np.arange(-SYNC_LAGS, SYNC_LAGS + 1)[:, None]
    ix, iy = np.arange(n) + np.maximum(0, lags), np.arange(n) + np.maximum(0, -lags)
    ok = (ix < n) & (iy < n)
    cnt = ok.sum(1)[None, :, None]
    p = np.where(ok, x[:, np.minimum(ix, n - 1)], 0.0)
    q = np.where(ok, y[:, np.minimum(iy, n - 1)], 0.0)
    p = np.where(ok, p - p.sum(2, keepdims=True) / cnt, 0.0)
    q = np.where(ok, q - q.sum(2, keepdims=True) / cnt, 0.0)
    r = (p * q).sum((0, 2)) / np.sqrt((p * p).sum((0, 2)) * (q * q).sum((0, 2)) + 1e-9)
    return max(0.0, float(r.max()))


class _Pair:
    """Bằng chứng tích luỹ giữa hai người (a < b)."""

    def __init__(self):
        self.peaks = (deque(), deque())  # đỉnh đòn a->b và b->a
        self.x: deque = deque()
        self.bonus: deque = deque()
        self.shove: deque = deque()
        self.dist = 9.0
        self.last_hit = -math.inf
        self.victim: int | None = None
        self.side = 1.0
        self.fall_ref = 0.0
        self.got_push = self.got_fall = True
        self.seen = 0.0

    def bank(self, t: float, x: float) -> float:
        """Ghi bằng chứng của khung này, trả điểm thô 0-100."""
        self.x.append((t, x, min(0.2, t - self.x[-1][0]) if self.x else 0.0))
        trim(self.x, t, WINDOW_S)
        trim(self.bonus, t, WINDOW_S)
        total = sum(v * dt for _, v, dt in self.x) - self.x[0][1] * self.x[0][2]
        return 100 * min(1.0, (total + sum(b for _, b in self.bonus)) / NEED_S)


class KineticAnalyzer(ViolenceAnomalyAnalyzer):
    name = "kinetic"

    def __init__(self):
        self.sens = self.prox = 1.0
        self.solo = False
        self.reset()

    def reset(self) -> None:
        self.bodies: dict[int, _Body] = {}
        self.pairs: dict[tuple[int, int], _Pair] = {}
        self.score = 0.0
        self._t: float | None = None
        self._solo_e: deque = deque()
        self._solo_x: deque = deque()

    def configure(self, sensitivity_pct: float, proximity_pct: float) -> None:
        self.sens, self.prox = sensitivity_pct / 100, proximity_pct / 100

    def set_solo(self, on: bool) -> None:
        self.solo = on
        self._solo_e.clear()
        self._solo_x.clear()

    def update(self, packet: SkeletonPacket) -> AnalyzerOutput:
        start = time.perf_counter()
        t = packet.t_media
        real, ghosts = [], []
        step = t - self._t if self._t is not None else 0.0
        for p in packet.persons:
            if p.is_ghost:
                ghosts.append(p)
                continue
            b = self.bodies.get(p.track_id)
            if b is None:
                b = self.bodies[p.track_id] = _Body(t)
            b.update(t, p.kpts, p.conf, self.sens, step)
            if b.L >= MIN_TORSO_PX:
                real.append(p.track_id)
        real = sorted(real, key=lambda i: -self.bodies[i].L)[:MAX_PERSONS]
        ghost_ids = []
        for g in ghosts:
            b = self.bodies.get(g.track_id)
            if b is not None and b.t is not None:
                shift = (g.kpts[[L_SHO, R_SHO]].mean(0) - b.sh).astype(float)
                b.sh, b.hip, b.head, b.center = b.sh + shift, b.hip + shift, b.head + shift, b.center + shift
                ghost_ids.append(g.track_id)

        raw, found = self._score_pairs(t, real, ghost_ids)
        if self.solo:
            raw = max(raw, self._score_solo(t, real))
        self._smooth(t, raw)
        feats = {i: {"speed": self.bodies[i].speed.tolist(), "accel": self.bodies[i].accel.tolist()} for i in real}
        self._purge(t)
        return AnalyzerOutput(self.score, tuple(found), feats, (time.perf_counter() - start) * 1000)

    def _smooth(self, t: float, raw: float) -> None:
        if self._t is None:
            self.score = raw
        else:
            tau = RISE_S if raw > self.score else FALL_S
            self.score += (raw - self.score) * (1 - math.exp(-max(0.0, t - self._t) / tau))
        self._t = t

    def _score_solo(self, t: float, real: list[int]) -> float:
        if real:
            self._solo_e.append((t, max(max(self.bodies[i].energy) for i in real)))
            trim(self._solo_e, t, HOLD_S)
            held = max(e for _, e in self._solo_e)
            dt = min(0.2, t - self._solo_x[-1][0]) if self._solo_x else 0.0
            self._solo_x.append((t, held * dt))
        trim(self._solo_x, t, WINDOW_S)
        return 100 * min(1.0, sum(v for _, v in self._solo_x) / NEED_S)

    def _score_pairs(self, t: float, real: list[int], ghosts: list[int]) -> tuple[float, list]:
        ids = real + ghosts
        found, best, done = [], 0.0, set()
        if len(ids) > 1 and real:
            contact, aim = self._strikes(t, ids)
            for x in range(len(real)):
                for y in range(x + 1, len(ids)):
                    i, j = (x, y) if ids[x] < ids[y] else (y, x)
                    key = (ids[i], ids[j])
                    s = self._score_pair(t, key, i, j, contact, aim, y >= len(real), ids[x])
                    if s is not None:
                        done.add(key)
                        best = max(best, s)
                        if s > 1:
                            found.append((*key, s))
        for key, st in self.pairs.items():
            if key not in done:
                s = st.bank(t, 0.0)
                best = max(best, s)
        return best, found

    def _strikes(self, t: float, ids: list[int]) -> tuple[np.ndarray, np.ndarray]:
        """Với mọi cặp có hướng A->B và 4 chi: mức tiếp xúc, và năng lượng nhân hướng của đòn."""
        bs = [self.bodies[i] for i in ids]
        tip = np.stack([b.tip for b in bs])[:, None]           # (A,1,4,2)
        vel = np.stack([b.vel for b in bs])[:, None]
        tip_ok = np.stack([b.tip_ok for b in bs])[:, None]
        energy = np.array([b.energy for b in bs])
        for n, b in enumerate(bs):
            if energy[n, 0] > 0 or energy[n, 1] > 0:
                energy[n, :2] *= 1 - smooth(b.mirror(t), *MIRROR)
        sh = np.stack([b.sh for b in bs])[None, :, None]        # (1,B,1,2)
        hip = np.stack([b.hip for b in bs])[None, :, None]
        head = np.stack([b.head for b in bs])[None, :, None]
        L = np.array([b.L for b in bs])
        lab = ((L[:, None] + L[None]) / 2)[:, :, None]          # (A,B,1)
        axis = hip - sh
        u = np.clip(((tip - sh) * axis).sum(-1) / np.maximum((axis * axis).sum(-1), 1e-9), 0, 1)
        near = sh + u[..., None] * axis
        diff_t, diff_h = near - tip, head - tip
        d_t = np.sqrt((diff_t * diff_t).sum(-1))
        d_h = np.sqrt((diff_h * diff_h).sum(-1))
        torso = d_t - 0.30 * lab < d_h - 0.32 * lab
        gap = np.maximum(0, np.where(torso, d_t - 0.30 * lab, d_h - 0.32 * lab)) / lab
        to = np.where(torso[..., None], diff_t, diff_h)
        dist = np.where(torso, d_t, d_h)
        cos = (vel * to).sum(-1) / np.maximum(np.sqrt((vel * vel).sum(-1)) * dist, 1e-9)
        aim = np.where(dist > 0.12 * lab, np.clip((cos - 0.1) / 0.5, 0, 1), 1.0) * energy[:, None]
        contact = 1 - smooth_arr(gap, GAP[0] * self.prox, GAP[1] * self.prox)
        steady = np.array([t >= b.unsure for b in bs])[None, :, None]  # vị trí người bị đánh cũng phải tin được
        return np.where(tip_ok & steady, contact, 0.0), np.where(tip_ok, aim, 0.0)

    def _score_pair(self, t, key, i, j, contact, aim, ghost: bool, seen_id: int) -> float | None:
        a, b = self.bodies[key[0]], self.bodies[key[1]]
        lab = (a.L + b.L) / 2
        d = math.hypot(*(a.hip - b.hip)) / lab
        st = self.pairs.get(key)
        if ghost and (st is None or st.dist > 1.7):
            return None
        if d > 4.0:
            return None
        if st is None:
            st = self.pairs[key] = _Pair()
        st.seen = t
        a_real = not ghost or seen_id == key[0]
        b_real = not ghost or seen_id == key[1]
        hit_a = self._strike(t, st.peaks[0], contact[i, j], aim[i, j], a) if a_real else 0.0
        hit_b = self._strike(t, st.peaks[1], contact[j, i], aim[j, i], b) if b_real else 0.0
        depth = smooth(min(a.L, b.L) / max(a.L, b.L), *DEPTH)
        q = max(hit_a, hit_b) * depth
        if q > 0.1 and not ghost:
            q *= 1 - smooth(self._sync(t, a, b), *SYNC)

        va = a.drift if a_real else np.zeros(2)
        vb = b.drift if b_real else np.zeros(2)
        st.shove.append((t, math.hypot(*(va - vb)) / lab))
        trim(st.shove, t, 1.0)
        agit = [p.agitation for p, r in ((a, a_real), (b, b_real)) if r]
        clinch = ((1 - smooth(d, CLINCH[0] * self.prox, CLINCH[1] * self.prox))
                  * smooth(sum(agit) / len(agit), *AGITATION) * smooth(rms(st.shove), *SHOVE) * depth)
        x = max(smooth(q, *EVIDENCE), clinch)

        if q > 0.25 and t - st.last_hit > 0.35:
            hitter, victim = (a, b) if hit_a >= hit_b else (b, a)
            st.last_hit = t
            st.victim = key[1] if hit_a >= hit_b else key[0]
            st.side = 1.0 if victim.center[0] >= hitter.center[0] else -1.0
            st.fall_ref = victim.center[1]
            st.got_push = st.got_fall = False
        self._reaction(t, st, a_real, b_real, key)
        st.dist = d
        return st.bank(t, x)

    @staticmethod
    def _strike(t: float, peaks: deque, contact: np.ndarray, aim: np.ndarray, hitter: _Body) -> float:
        """Giữ đỉnh 0.25 giây: lúc nắm đấm nhanh nhất thì chưa chạm, lúc chạm thì đã chậm lại."""
        peaks.append((t, aim.tolist()))
        trim(peaks, t, HOLD_S)
        if t - hitter.born < MIN_AGE_S:
            return 0.0
        live = [p for t0, p in peaks if t0 >= hitter.reset_at]
        return max((max(p[n] for p in live) * c for n, c in enumerate(contact.tolist()) if c > 0), default=0.0)

    def _sync(self, t: float, a: _Body, b: _Body) -> float:
        x, y = a.beat(t), b.beat(t)
        if x is None or y is None:
            return 0.0
        n = min(x[1], y[1])
        return sync_score(x[0][:, -n:], y[0][:, -n:])

    def _reaction(self, t: float, st: _Pair, a_real: bool, b_real: bool, key: tuple) -> None:
        """Thưởng bằng chứng khi nạn nhân bật lùi hoặc ngã gục ngay sau đòn."""
        since = t - st.last_hit
        if st.victim is None or since > 1.6 or not (a_real if st.victim == key[0] else b_real):
            return
        v = self.bodies[st.victim]
        if since <= 0.45 and not st.got_push and len(v.upper) > 3:
            t1, x1 = v.upper[-1]
            for t0, x0 in reversed(v.upper):
                if t1 - t0 > 0.2:
                    break
                if t1 - t0 >= 0.08:
                    r = (x1 - x0) * st.side / (t1 - t0) / v.L * v.k
                    if r > 1.3:
                        st.got_push = True
                        st.bonus.append((t, 0.15 * smooth(r, 1.0, 2.6)))
                    break
        if not st.got_fall and v.angle > 55 and (v.center[1] - st.fall_ref) / v.L > 0.5:
            st.got_fall = True
            st.bonus.append((t, 0.40))

    def _purge(self, t: float) -> None:
        for i in [i for i, b in self.bodies.items() if t - b.t > 3.0]:
            del self.bodies[i]
        for k in [k for k, p in self.pairs.items() if t - p.seen > 2.5 or k[0] not in self.bodies or k[1] not in self.bodies]:
            del self.pairs[k]
