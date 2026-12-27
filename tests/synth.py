"""Sinh chuỗi khung xương tổng hợp để kiểm công thức chấm điểm. Mô tả: MASTER_PROMPT.md, Phụ lục A.

Đơn vị là chiều dài thân L, trục y hướng xuống. Đây không phải dữ liệu người thật.
"""
from __future__ import annotations

import numpy as np

from app.identity import RawDetection
from app.types import (L_ANK, L_EAR, L_ELB, L_EYE, L_HIP, L_KNE, L_SHO, L_WRI, NOSE, R_ANK, R_EAR, R_ELB, R_EYE,
                       R_HIP, R_KNE, R_SHO, R_WRI)

HZ = 240
UPPER_ARM, FOREARM, THIGH, SHIN = 0.646, 0.507, 0.85, 0.854
PX = 120.0  # pixel trên mỗi L khi xuất ra dạng phát hiện
TAU = 2 * np.pi

LATERAL = np.zeros(17)
LATERAL[[L_SHO, L_ELB, L_WRI]], LATERAL[[R_SHO, R_ELB, R_WRI]] = -0.45, 0.45
LATERAL[[L_HIP, L_KNE, L_ANK]], LATERAL[[R_HIP, R_KNE, R_ANK]] = -0.30, 0.30


def ease(u):
    u = np.clip(u, 0, 1)
    return u ** 3 * (10 - 15 * u + 6 * u * u)


def bend(root, target, a, b, side):
    """Động học ngược hai đoạn: trả vị trí khớp giữa và khớp cuối."""
    d = target - root
    r = np.linalg.norm(d, axis=1)
    reach = (a + b) * 0.995
    d = d * np.where(r > reach, reach / np.maximum(r, 1e-9), 1.0)[:, None]
    r = np.maximum(np.linalg.norm(d, axis=1), 1e-6)
    cos = np.clip((a * a + r * r - b * b) / (2 * a * r), -1, 1)
    u = d / r[:, None]
    n = np.stack([-u[:, 1], u[:, 0]], 1) * np.asarray(side).reshape(-1, 1)
    return root + a * (cos[:, None] * u + np.sqrt(1 - cos * cos)[:, None] * n), root + d


class Actor:
    """Một người: quỹ đạo hông, độ nghiêng thân, vị trí tay so với vai và chân so với hông."""

    def __init__(self, n: int, x: float, facing: float, scale: float = 1.0):
        self.n, self.scale = n, scale
        self.t = np.arange(n) / HZ
        self.hip = np.zeros((n, 2))
        self.hip[:, 0] = x
        self.s = np.full(n, float(facing))
        self.lean = np.zeros(n)
        self.hand = np.zeros((n, 2, 2))
        self.hand[:, :, 0], self.hand[:, :, 1] = 0.08 * facing, 1.08
        self.foot = np.zeros((n, 2, 2))
        self.foot[:, 0], self.foot[:, 1] = [-0.18, 1.68], [0.18, 1.68]
        self.shoulder = np.zeros((n, 2, 2))

    def guard(self):
        self.hand[:, 0] = np.stack([0.36 * self.s, np.full(self.n, -0.12)], 1)
        self.hand[:, 1] = np.stack([0.24 * self.s, np.full(self.n, -0.02)], 1)

    def move(self, limb, k, t0, dur, target, back_dur, back=None):
        """Đưa tay hoặc chân thứ k tới target trong dur giây rồi rút về trong back_dur giây."""
        i0 = int(t0 * HZ)
        if i0 >= self.n - 2:
            return
        start, target = limb[i0, k].copy(), np.asarray(target, float)
        home = start if back is None else np.asarray(back, float)
        t = self.t - t0
        go = (t >= 0) & (t < dur)
        limb[go, k] = start + (target - start) * ease(t[go] / dur)[:, None]
        if back_dur > 0:
            ret = (t >= dur) & (t < dur + back_dur)
            limb[ret, k] = target + (home - target) * ease((t[ret] - dur) / back_dur)[:, None]

    def recoil(self, t0, angle, shift):
        t = self.t - t0
        f = np.where(t < 0, 0, np.where(t < 0.12, ease(t / 0.12), 1 - ease((t - 0.12) / 0.45)))
        self.lean += -angle * f * self.s
        self.hip[:, 0] -= shift * ease(t / 0.25) * self.s

    def walk(self, v, freq=1.0, arm=0.35, leg=0.6):
        ph = TAU * freq * self.t
        self.hip[:, 0] += np.cumsum(np.full(self.n, v)) / HZ
        for k, g in ((0, 1), (1, -1)):
            self.hand[:, k, 0] = arm * g * np.sin(ph)
            self.hand[:, k, 1] = 1.05 - 0.1 * np.abs(np.sin(ph))
            self.foot[:, k, 0] = -leg * g * np.sin(ph)
            self.foot[:, k, 1] = 1.68 - 0.22 * np.maximum(0, g * np.cos(ph))

    def jack(self, freq, phase):
        """Bật nhảy dang tay."""
        w = 1 - np.cos(TAU * freq * self.t + phase)
        th = np.pi / 2 * w
        for k, g in ((0, -1), (1, 1)):
            self.hand[:, k, 0], self.hand[:, k, 1] = g * 1.14 * np.sin(th), 1.14 * np.cos(th)
            self.foot[:, k, 0] = g * (0.18 + 0.3 * w)

    def keypoints(self):
        K = np.zeros((self.n, 17, 2))
        up = np.stack([np.sin(self.lean), -np.cos(self.lean)], 1)
        neck = self.hip + up
        front = self.s[:, None] * np.array([[1.0, 0.0]])
        K[:, L_HIP], K[:, R_HIP] = self.hip + [-0.03, 0], self.hip + [0.03, 0]
        K[:, L_SHO] = neck + [-0.04, 0] + self.shoulder[:, 0]
        K[:, R_SHO] = neck + [0.04, 0] + self.shoulder[:, 1]
        head = neck + up * 0.42
        K[:, NOSE] = head + front * 0.16
        K[:, L_EYE] = K[:, R_EYE] = head + front * 0.12 + [0, -0.07]
        K[:, L_EAR] = K[:, R_EAR] = head - front * 0.05
        for k, (sh, el, wr) in enumerate(((L_SHO, L_ELB, L_WRI), (R_SHO, R_ELB, R_WRI))):
            K[:, el], K[:, wr] = bend(K[:, sh], K[:, sh] + self.hand[:, k], UPPER_ARM, FOREARM, -self.s)
        for k, (hp, kn, an) in enumerate(((L_HIP, L_KNE, L_ANK), (R_HIP, R_KNE, R_ANK))):
            K[:, kn], K[:, an] = bend(K[:, hp], K[:, hp] + self.foot[:, k], THIGH, SHIN, self.s)
        return K * self.scale


def punches(a, v, t0, t1, rng, gap=(0.35, 0.8), hit=0.8, head=0.6):
    t = t0 + rng.uniform(0, 0.3)
    while t < t1:
        k = int(rng.integers(2))
        hook = rng.random() < 0.5
        dur = rng.uniform(0.16, 0.25) * (1.35 if hook else 1.0)
        pre = 0.18 if hook else 0.0
        i = min(int((t + pre + dur) * HZ), a.n - 1)
        s = a.s[i]
        so = 0.3 * s
        high = -1.45 if rng.random() < head else -0.75
        target = np.array([v.hip[i, 0] - a.hip[i, 0] - so - 0.25 * s, high + 1.0 + rng.normal(0, 0.08)])
        home = a.hand[max(int(t * HZ) - 1, 0), k].copy()
        if hook:
            a.move(a.hand, k, t, pre, [-0.25 * s, 0.05 + rng.uniform(-0.2, 0.2)], 0)
        a.move(a.hand, k, t + pre, dur, target, rng.uniform(0.2, 0.34), home)
        a.hand[a.t >= t + pre + dur + 0.36, k] = home
        x = a.t - t - pre
        a.shoulder[:, k, 0] += so * np.where(x < 0, 0, np.where(x < dur, ease(x / dur), 1 - ease((x - dur) / 0.3)))
        if rng.random() < hit:
            v.recoil(t + pre + dur * 0.9, rng.uniform(0.12, 0.32), rng.uniform(0.0, 0.12))
        a.lean += 0.16 * s * np.where((x >= 0) & (x < dur + 0.3), np.sin(np.pi * np.clip(x / (dur + 0.3), 0, 1)), 0)
        t += pre + dur + rng.uniform(*gap)


def kicks(a, v, t0, t1, rng):
    t = t0 + rng.uniform(0, 0.3)
    while t < t1:
        k, dur = int(rng.integers(2)), rng.uniform(0.22, 0.32)
        i = min(int((t + dur) * HZ), a.n - 1)
        s = a.s[i]
        target = [v.hip[i, 0] - a.hip[i, 0] - 0.5 * s, rng.uniform(-0.2, 0.5)]
        a.move(a.foot, k, t, dur, target, rng.uniform(0.3, 0.42))
        x = a.t - t
        a.hip[:, 0] += 0.25 * s * np.where((x >= 0) & (x < dur + 0.3), np.sin(np.pi * np.clip(x / (dur + 0.3), 0, 1)), 0)
        v.recoil(t + dur * 0.9, rng.uniform(0.08, 0.2), rng.uniform(0.05, 0.2))
        t += dur + 0.42 + rng.uniform(0.6, 1.0)


def chops(a, v, t0, t1, rng):
    """Giơ hai tay cầm gậy lên cao rồi bổ xuống."""
    t = t0 + rng.uniform(0, 0.3)
    while t < t1:
        dur = rng.uniform(0.18, 0.26)
        i = min(int((t + 0.4 + dur) * HZ), a.n - 1)
        s, tx = a.s[i], v.hip[i, 0] - a.hip[i, 0]
        for k in (0, 1):
            home = a.hand[max(int(t * HZ) - 1, 0), k].copy()
            a.move(a.hand, k, t, 0.4, [(0.05 + 0.1 * k) * s, -1.02], 0)
            a.move(a.hand, k, t + 0.4, dur, [tx - (0.45 + 0.1 * k) * s, -0.35], 0.35, home)
            a.hand[a.t >= t + 0.4 + dur + 0.36, k] = home
        v.recoil(t + 0.4 + dur * 0.9, rng.uniform(0.12, 0.3), rng.uniform(0, 0.12))
        t += 0.4 + dur + rng.uniform(0.5, 0.9)


def flails(a, v, t0, t1, rng):
    """Vung tay loạn xạ từ trên cao xuống đầu, vai đối phương."""
    t = t0 + rng.uniform(0, 0.3)
    while t < t1:
        k = int(rng.integers(2))
        dur, up = rng.uniform(0.17, 0.27), rng.uniform(0.18, 0.28)
        i = min(int((t + up + dur) * HZ), a.n - 1)
        s, tx = a.s[i], v.hip[i, 0] - a.hip[i, 0]
        home = a.hand[max(int(t * HZ) - 1, 0), k].copy()
        a.move(a.hand, k, t, up, [-0.2 * s, rng.uniform(-1.05, -0.6)], 0)
        a.move(a.hand, k, t + up, dur, [tx - 0.35 * s, rng.uniform(-0.5, 0.1)], 0.28, home)
        a.hand[a.t >= t + up + dur + 0.29, k] = home
        if rng.random() < 0.6:
            v.recoil(t + up + dur * 0.9, rng.uniform(0.1, 0.28), rng.uniform(0, 0.1))
        t += up + dur + rng.uniform(0.15, 0.45)


NORMAL = [f"N{i:02d}" for i in range(1, 24)]
FIGHT = [f"F{i:02d}" for i in range(1, 12)]
FIGHT_START = 2.0


def make_scene(name: str, rng, seconds: float = 8.0):
    """Trả (danh sách quỹ đạo khớp, tuỳ chọn quan sát)."""
    n = int(seconds * HZ)
    t = np.arange(n) / HZ
    end = seconds - 0.5
    opt = {"miss": [], "swap": [], "shake": 0.0, "blur": 1.0}

    def pair(d, face_b=-1):
        return Actor(n, 0, 1), Actor(n, d, face_b)

    if name in ("N01", "N02"):
        a, b = pair(4.0 if name == "N01" else 1.6)
        amp, y = (0.45, -0.8) if name == "N01" else (0.42, -0.85)
        a.hand[:, 0, 0], a.hand[:, 0, 1] = amp * np.sin(TAU * rng.uniform(1.6, 2.4) * t), y
    elif name == "N03":
        a, b = pair(2.6)
        for p, g in ((a, 1), (b, -1)):
            p.hip[:, 0] += g * 1.02 * ease((t - 1.2) / 1.1)
            for k in (0, 1):
                goal = [0.75 * p.s[0], 0.25 + 0.2 * k]
                p.move(p.hand, k, 1.6, 0.6, goal, 0)
                p.hand[t >= 2.2, k] = goal
            m = t > 2.6
            p.hand[m, 0, 0] += 0.1 * np.sin(TAU * rng.uniform(1.8, 2.6) * t[m])
    elif name == "N04":
        a, b = pair(7.0)
        v = rng.uniform(2.3, 3.2)
        a.walk(v, rng.uniform(0.9, 1.1))
        b.walk(-v, rng.uniform(0.9, 1.1))
    elif name == "N05":
        a, b = pair(9.0)
        a.walk(rng.uniform(5.5, 7), 1.5, 0.5, 0.9)
        a.lean += 0.15
    elif name == "N06":
        a, b = pair(rng.uniform(1.3, 1.7))
        for p in (a, b):
            for k in (0, 1):
                f = rng.uniform(0.6, 1.2)
                p.hand[:, k, 0] = (0.45 + 0.22 * np.sin(TAU * f * t + rng.uniform(0, 6))) * p.s
                p.hand[:, k, 1] = 0.45 + 0.25 * np.sin(TAU * f * 1.3 * t)
    elif name == "N07":
        a, b = pair(1.7)
        for p in (a, b):
            p.move(p.hand, 0, 1.5, 0.5, [0.72 * p.s[0], 0.55], 0)
            m = t >= 2.0
            p.hand[m, 0, 0], p.hand[m, 0, 1] = 0.72 * p.s[0], 0.55 + 0.1 * np.sin(TAU * 2.5 * t[m])
    elif name == "N08":
        a, b = pair(1.9)
        for q in (1.5, 3.2, 4.9):
            for p in (a, b):
                p.move(p.hand, 0, q, 0.3, [0.92 * p.s[0], -0.55], 0.5)
    elif name == "N09":
        a, b = pair(2.2, 1)
        f = rng.uniform(0.9, 1.2)
        a.jack(f, 0)
        b.jack(f, rng.uniform(0, 0.6))
    elif name == "N10":
        a, b = pair(1.2)
        f = rng.uniform(1.0, 1.5)
        for p in (a, b):
            p.hip[:, 0] += 0.2 * np.sin(np.pi * f * t)
            p.lean += 0.1 * np.sin(TAU * f * t)
            for k in (0, 1):
                p.hand[:, k, 0] = (0.55 + 0.3 * np.sin(TAU * f * t + k * np.pi)) * p.s
                p.hand[:, k, 1] = 0.1 + 0.4 * np.sin(TAU * f * t + k)
    elif name == "N11":
        a, b = Actor(n, 0, 1), Actor(n, 1.5, -1, 0.5)
        a.guard()
        punches(a, Actor(n, 2.0, -1), 1.5, end, rng, hit=0)
    elif name == "N12":
        a, b = pair(7.0)
        a.walk(2.8)
        b.walk(-2.8)
        opt["swap"] = [1.25]
    elif name == "N13":
        a, b = pair(1.5)
        opt["shake"] = 0.18
    elif name == "N14":
        a, b = Actor(n, 0, 1), None
        a.guard()
        punches(a, Actor(n, 1.9, -1), 1.5, end, rng, hit=0)
    elif name == "N15":
        a, b = pair(1.7)
        for p in (a, b):
            for k, g in ((0, -1), (1, 1)):
                f, o = rng.uniform(1.0, 1.8, 3), rng.uniform(0, 6, 3)
                p.hand[:, k, 0] = g * 0.45 + 0.3 * np.sin(TAU * f[0] * t + o[0]) + 0.18 * np.sin(TAU * f[1] * t + o[1])
                p.hand[:, k, 1] = 0.1 + 0.5 * np.sin(TAU * f[2] * t + o[2])
            p.hip[:, 0] += 0.12 * np.sin(TAU * 1.1 * t + rng.uniform(0, 6))
    elif name == "N16":
        a, b = pair(1.4)
        for q in (1.5, 3.6, 5.8):
            a.move(a.hand, 0, q + rng.uniform(0, 0.3), rng.uniform(0.28, 0.4), [0.95, 0.05], 0.5)
    elif name == "N17":
        a, b = pair(0.7)
        for p in (a, b):
            p.hip[:, 1] -= 0.22 * np.abs(np.sin(TAU * 1.1 * t))
            for k in (0, 1):
                p.hand[:, k] = [0.75 * p.s[0], 0.2 + 0.2 * k]
    elif name == "N18":
        a, b = pair(0.9, 1)
        a.walk(2.6, 0.95)
        b.walk(2.6, 1.02)
    elif name == "N19":
        a, b = pair(1.9)
        for q in (1.5, 4.0):
            a.move(a.hand, 0, q, 0.35, [0.95, 0.2], 0.5)
            b.move(b.hand, 0, q + 0.1, 0.35, [-0.9, 0.2], 0.5)
    elif name == "N20":
        a, b = pair(1.3)
        u = ease((t - 2) / 0.7)
        b.hip[:, 1] += 0.85 * u
        b.foot[:, :, 1] -= 0.8 * u[:, None]
        b.foot[:, :, 0] -= 0.5 * u[:, None]
    elif name == "N21":
        a, b = pair(2.0, 1)
        a.jack(rng.uniform(0.9, 1.2), 0)
    elif name == "N22":
        a, b = pair(2.0, 1)
        f, lag = rng.uniform(0.6, 0.9), rng.uniform(0, 0.2)
        for p, d in ((a, 0.0), (b, lag)):
            for k, g in ((0, -1), (1, 1)):
                th = np.pi / 2 * (1 - np.cos(TAU * f * (t - d) + np.pi * k))
                p.hand[:, k, 0], p.hand[:, k, 1] = g * 1.1 * np.sin(th), 1.1 * np.cos(th)
    elif name == "N23":
        a, b = pair(2.2, 1)
        a.jack(rng.uniform(0.85, 1.0), 0)
        b.jack(rng.uniform(1.05, 1.25), rng.uniform(0, 6))
    elif name in ("F01", "F02", "F08", "F09"):
        a, b = pair({"F02": 2.15, "F09": 1.6}.get(name, 1.8))
        a.guard()
        b.guard()
        punches(a, b, 2.0, end, rng)
        punches(b, a, 2.2, end, rng)
        if name == "F08":
            opt["blur"] = 2.2
        if name == "F09":
            opt["swap"], opt["miss"] = [2.7, 3.4, 4.3, 5.1], [(0, 3.8, 4.1)]
    elif name == "F03":
        a, b = pair(1.3)
        a.guard()
        b.guard()
        punches(a, b, 2.0, end, rng, gap=(0.2, 0.5))
    elif name == "F04":
        a, b = pair(2.35)
        a.guard()
        b.guard()
        kicks(a, b, 2.0, end, rng)
        kicks(b, a, 2.6, end, rng)
    elif name in ("F05", "F06"):
        a, b = pair(0.75)
        on = t > 2
        for p in (a, b):
            p.guard()
            for _ in range(4):
                f = rng.uniform(0.5, 1.6)
                p.hip[:, 0] += on * 0.16 * np.sin(TAU * f * t + rng.uniform(0, 6))
                p.lean += on * 0.11 * np.sin(TAU * f * 1.2 * t + rng.uniform(0, 6))
            for k in (0, 1):
                for _ in range(3):
                    f = rng.uniform(1.0, 2.6)
                    p.hand[:, k, 0] += on * 0.24 * np.sin(TAU * f * t + rng.uniform(0, 6))
                    p.hand[:, k, 1] += on * 0.24 * np.sin(TAU * f * t + rng.uniform(0, 6))
        if name == "F05":
            opt["miss"] = [(1, 3.0, 5.0)]
    elif name == "F07":
        a, b = pair(1.8)
        a.guard()
        punches(a, b, 2.0, 2.31, rng, hit=1.0, head=1.0)
        u = ease((t - 2.65) / 0.7)
        b.lean += -u * 1.4 * b.s
        b.hip[:, 1] += 1.35 * u
        b.hip[:, 0] -= 0.5 * u * b.s
        b.foot[:, :, 1] -= 1.3 * u[:, None]
        b.foot[:, :, 0] -= (u * b.s)[:, None]
    elif name == "F10":
        a, b = pair(1.5)
        a.guard()
        b.guard()
        chops(a, b, 2.0, 7.3, rng)
    elif name == "F11":
        a, b = pair(1.7)
        a.guard()
        b.guard()
        flails(a, b, 2.0, 7.4, rng)
        flails(b, a, 2.1, 7.4, rng)
    else:
        raise ValueError(name)
    return [p.keypoints() for p in (a, b) if p is not None], opt


def project(tracks, yaw_deg: float, pitch_deg: float):
    """Chiếu lên ảnh khi hướng đánh lệch yaw khỏi mặt phẳng ảnh và camera chúc xuống pitch."""
    f, a = np.deg2rad(yaw_deg), np.deg2rad(pitch_deg)
    out = []
    for i, k in enumerate(tracks):
        z = LATERAL * (1 if i == 0 else -1) * (1 if yaw_deg else 0)
        x, y = k[:, :, 0], k[:, :, 1]
        depth = x * np.sin(f) - z * np.cos(f)
        out.append(np.stack([x * np.cos(f) + z * np.sin(f), y * np.cos(a) - depth * np.sin(a)], 2))
    return out


def observe(tracks, opt, fps: float, rng):
    """Giả lập camera và mô hình pose: lấy mẫu lệch nhịp, nhoè, nhiễu, lật tay, mất dấu, đổi ID."""
    n = len(tracks[0])
    expo = int(HZ / 30)
    ids = list(range(1, len(tracks) + 1))
    swaps, fresh, gone = sorted(opt["swap"]), 50, set()
    phase = rng.uniform(0, 6, 2)
    frames, t = [], 0.05
    while t < n / HZ - 0.05:
        i = int(t * HZ)
        shake = opt["shake"] * np.sin(TAU * np.array([3.0, 3.7]) * t + phase)
        while swaps and t >= swaps[0]:
            swaps.pop(0)
            if len(ids) > 1:
                ids[0], ids[1] = ids[1], ids[0]
        dets = []
        for m, k in enumerate(tracks):
            if any(who == m and a <= t < b for who, a, b in opt["miss"]):
                gone.add(m)
                continue
            if m in gone:
                gone.discard(m)
                ids[m], fresh = fresh, fresh + 1
            seg = k[max(0, i - expo):i + 1]
            size = np.linalg.norm(seg[-1, [L_SHO, R_SHO]].mean(0) - seg[-1, [L_HIP, R_HIP]].mean(0))
            v = np.linalg.norm(seg[-1] - seg[0], axis=1) / (expo / HZ) / max(size, 0.3)
            noise = 0.02 + 0.004 * opt["blur"] * v[:, None]
            q = seg.mean(0) + rng.normal(0, 1, (17, 2)) * noise * max(size, 0.4)
            c = np.clip(0.92 - 0.03 * opt["blur"] * v + rng.normal(0, 0.04, 17), 0.03, 0.98)
            drop = rng.random(17) < np.clip((v * opt["blur"] - 7) / 22, 0, 0.6)
            c[drop] = rng.uniform(0.02, 0.25, drop.sum())
            q[drop] += rng.normal(0, 0.25, (int(drop.sum()), 2))
            if rng.random() < 0.015:
                q[[L_ELB, R_ELB, L_WRI, R_WRI]] = q[[R_ELB, L_ELB, R_WRI, L_WRI]]
            dets.append(detection(ids[m], q + shake, c))
        frames.append((t, dets))
        t += max(0.02, rng.normal(1 / fps, 0.12 / fps))
    return frames


def detection(raw_id: int, q_units, conf, origin=(500.0, 400.0)) -> RawDetection:
    px = np.asarray(q_units) * PX + np.asarray(origin)
    x0, y0 = px.min(0)
    x1, y1 = px.max(0)
    return RawDetection(raw_id, px.astype(np.float32), np.asarray(conf, np.float32),
                        (float(x0), float(y0), float(x1), float(y1)))


def hide_lower_body(frames, rng):
    """Người ngồi trước bàn: hông và chân có toạ độ bừa, độ tin cậy thấp."""
    low = [L_HIP, R_HIP, L_KNE, R_KNE, L_ANK, R_ANK]
    for _, dets in frames:
        for d in dets:
            d.kpts, d.conf = d.kpts.copy(), d.conf.copy()
            d.kpts[low] = d.kpts[L_SHO] + rng.normal(0, 0.8 * PX, (6, 2)).astype(np.float32)
            d.conf[low] = rng.uniform(0.02, 0.2, 6)
    return frames


def solo_scene(kind: str, rng, seconds: float = 7.0):
    n = int(seconds * HZ)
    t = np.arange(n) / HZ
    p = Actor(n, 0, 1)
    if kind == "punch":
        p.guard()
        punches(p, Actor(n, 1.9, -1), 1.5, 6.5, rng, hit=0)
    elif kind == "kick":
        p.guard()
        kicks(p, Actor(n, 2.35, -1), 1.5, 6.5, rng)
    elif kind == "wave":
        p.hand[:, 0, 0], p.hand[:, 0, 1] = 0.3 * np.sin(TAU * 1.2 * t), -0.8
    elif kind == "walk":
        p.walk(2.8)
    elif kind == "type":
        p.hand[:, :, 0], p.hand[:, :, 1] = 0.6, 0.55 + 0.02 * np.sin(TAU * 5 * t)[:, None]
    else:
        raise ValueError(kind)
    return [p.keypoints()], {"miss": [], "swap": [], "shake": 0.0, "blur": 1.0}
