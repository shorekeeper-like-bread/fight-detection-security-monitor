"""Mô hình học từ video thật: nhìn khung xương 2 giây gần nhất của một cặp người, trả xác suất ẩu đả.

Chỉ nhận toạ độ khớp, không nhận ảnh. Huấn luyện bằng tools/train_fight.py.
"""
from __future__ import annotations

import logging
import math
import time
from itertools import combinations
from pathlib import Path

import numpy as np
import torch
from torch import nn

from app.analyzers.base import SkeletonWindow, ViolenceAnomalyAnalyzer
from app.types import AnalyzerOutput, SkeletonPacket

log = logging.getLogger("analyzer")
ROOT = Path(__file__).resolve().parent.parent.parent
FRAMES, HZ = 30, 15.0
STEP_S = 0.25      # chấm lại sau mỗi chừng này giây
MIN_SEEN_S = 1.0   # chưa đủ chừng này giây hình thì chưa chấm
MAX_PEOPLE, MAX_PAIRS, REACH = 8, 4, 2.0  # REACH: khoảng cách hai người, tính theo chiều cao khung bao


TIPS, HIPS_SHOULDERS = [9, 10, 15, 16], [5, 6, 11, 12]


def _change(z: torch.Tensor, seen: torch.Tensor | None = None) -> torch.Tensor:
    """Thay đổi giữa hai mốc thời gian liền nhau (trục 2)."""
    v = torch.zeros_like(z)
    v[:, :, 1:] = z[:, :, 1:] - z[:, :, :-1]
    if seen is not None:
        v[:, :, 1:] *= seen[:, :, 1:] * seen[:, :, :-1]
    return 3 * v.clamp(-1.5, 1.5)


class FightNet(nn.Module):
    """Đầu vào: tư thế từng người tính từ hông của họ, và khoảng cách tay chân người này tới đầu, vai, hông người kia."""

    def __init__(self, width: int = 64, drop: float = 0.4):
        super().__init__()
        self.body = nn.Sequential(
            nn.Dropout1d(0.1), nn.Conv1d(222, width, 1), nn.BatchNorm1d(width), nn.ReLU(), nn.Dropout(drop / 2),
            nn.Conv1d(width, width, 5, padding=2), nn.BatchNorm1d(width), nn.ReLU(), nn.Dropout(drop / 2),
            nn.Conv1d(width, width, 5, padding=4, dilation=2), nn.BatchNorm1d(width), nn.ReLU())
        self.head = nn.Sequential(nn.Dropout(drop), nn.Linear(2 * width, 1))

    @staticmethod
    def features(x: torch.Tensor) -> torch.Tensor:
        flat = lambda z: z.permute(0, 1, 3, 4, 2).flatten(1, 3)
        xy, conf = x[:, :2].clamp(-6, 6), x[:, 2]
        seen = (x[:, 2:3] > 0.2).float()
        hip = xy[:, :, :, HIPS_SHOULDERS].mean(3, keepdim=True)
        own = (xy - hip) * seen
        both = (conf.amax((1, 2)) > 0).all(1).float()[:, None, None]
        body = torch.stack([xy[:, :, :, 0], xy[:, :, :, [5, 6]].mean(3), xy[:, :, :, [11, 12]].mean(3)], 3)
        reach = (xy[:, :, :, TIPS][:, :, :, :, None] - body.flip(-1)[:, :, :, None]).pow(2).sum(1).add(1e-6).sqrt()
        reach = reach.clamp(max=4).permute(0, 2, 3, 4, 1).flatten(1, 3) * both
        apart = (hip[..., 0] - hip[..., 1])[:, :, :, 0] * both
        return torch.cat([flat(own), flat(_change(own, seen)), conf.permute(0, 2, 3, 1).flatten(1, 2),
                          apart.abs(), _change(apart), reach, _change(reach)], 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """x: (N, 3, T, 17, 2) từ SkeletonWindow. Trả logit (N,)."""
        z = self.body(self.features(x))
        return self.head(torch.cat([z.amax(2), z.mean(2)], 1)).squeeze(1)


def groups(packet: SkeletonPacket) -> list[tuple[int, int | None]]:
    """Các cặp đứng gần nhau nhất; chỉ thấy một người (vật nhau che khuất) thì xét riêng người đó."""
    people = sorted((p for p in packet.persons if not p.is_ghost), key=lambda p: p.box[1] - p.box[3])[:MAX_PEOPLE]
    if len(people) == 1:
        return [(people[0].track_id, None)]
    near = []
    for a, b in combinations(people, 2):
        size = max((a.box[3] - a.box[1] + b.box[3] - b.box[1]) / 2, 1.0)
        d = math.hypot((a.box[0] + a.box[2] - b.box[0] - b.box[2]) / 2, (a.box[1] + a.box[3] - b.box[1] - b.box[3]) / 2)
        if d < REACH * size:
            near.append((d / size, a.track_id, b.track_id))
    return [(i, j) for _, i, j in sorted(near)[:MAX_PAIRS]]


class WindowSampler:
    """Cứ STEP_S giây trả một lần các cửa sổ (N, 3, T, 17, 2); huấn luyện và chạy thật dùng chung lớp này."""

    def __init__(self):
        self.window = SkeletonWindow(FRAMES, HZ)
        self.reset()

    def reset(self) -> None:
        self.window.reset()
        self._first: float | None = None
        self._last = -math.inf

    def push(self, packet: SkeletonPacket) -> tuple[list, np.ndarray] | None:
        self.window.push(packet)
        t = packet.t_media
        self._first = t if self._first is None else self._first
        if t - self._first < MIN_SEEN_S or t - self._last < STEP_S - 1e-3:
            return None
        self._last = t
        ids, xs = [], []
        for pair in groups(packet):
            x = self.window.tensor(*pair)
            if x is not None:
                ids.append(pair)
                xs.append(x)
        return ids, np.stack(xs) if xs else np.zeros((0, 3, FRAMES, 17, 2), np.float32)


class FightNetAnalyzer(ViolenceAnomalyAnalyzer):
    name = "fightnet"

    def __init__(self, weights: Path | dict):
        data = weights if isinstance(weights, dict) else torch.load(weights, map_location="cpu", weights_only=True)
        self.nets = []
        for state in data["nets"]:
            net = FightNet()
            net.load_state_dict(state)
            self.nets.append(net.eval())
        self.sampler = WindowSampler()
        self.reset()

    def reset(self) -> None:
        self.sampler.reset()
        self.score, self._before = 0.0, 0.0

    @torch.inference_mode()
    def update(self, packet: SkeletonPacket) -> AnalyzerOutput:
        start = time.perf_counter()
        got = self.sampler.push(packet)
        pairs = ()
        if got is not None:
            ids, x = got
            now = 0.0
            if ids:
                x = torch.from_numpy(x)
                x = torch.cat([x, x.flip(-1)])  # đổi chỗ hai người thì kết quả phải như nhau
                p = torch.stack([torch.sigmoid(n(x)) for n in self.nets]).mean(0).view(2, -1).mean(0).numpy() * 100
                now = float(p.max())
                pairs = tuple((i, j, float(s)) for (i, j), s in zip(ids, p) if j is not None and s > 1)
            self.score, self._before = (now + self._before) / 2, now
        return AnalyzerOutput(self.score, pairs, {}, (time.perf_counter() - start) * 1000)


def load_learned(path: Path = ROOT / "models" / "fightnet.pt") -> FightNetAnalyzer | None:
    """Mô hình đã huấn luyện. Thiếu hoặc hỏng thì trả None, ứng dụng chạy bằng công thức như trước."""
    if not path.exists():
        return None
    try:
        return FightNetAnalyzer(path)
    except Exception:
        log.exception("Không nạp được %s, dùng công thức", path.name)
        return None
