"""Giao diện chung cho bộ chấm điểm. Muốn cắm ST-GCN hay PoseConv3D thì kế thừa lớp ở đây."""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections import deque

import numpy as np

from app.types import L_HIP, L_SHO, R_HIP, R_SHO, AnalyzerOutput, SkeletonPacket


class ViolenceAnomalyAnalyzer(ABC):
    """Nhận chuỗi SkeletonPacket (chỉ số, không ảnh) và trả điểm bạo lực 0-100."""

    name: str = "base"

    @abstractmethod
    def reset(self) -> None:
        """Xoá mọi trạng thái, gọi khi đổi nguồn hoặc video lặp lại."""

    @abstractmethod
    def update(self, packet: SkeletonPacket) -> AnalyzerOutput:
        """Xử lý một khung."""


class SkeletonWindow:
    """Gom khung xương của một cặp thành tensor (C=3, T, V=17, M=2) cho mô hình học sâu."""

    def __init__(self, frames: int = 48, hz: float = 15.0):
        self.frames, self.hz = frames, hz
        self._hist: deque[SkeletonPacket] = deque()

    def reset(self) -> None:
        self._hist.clear()

    def push(self, packet: SkeletonPacket) -> None:
        self._hist.append(packet)
        while packet.t_media - self._hist[0].t_media > self.frames / self.hz + 0.5:
            self._hist.popleft()

    def tensor(self, id_a: int, id_b: int | None = None) -> np.ndarray | None:
        """Lấy mẫu lại đều theo thời gian, trừ tâm và chia chiều dài thân. None nếu chưa đủ dữ liệu."""
        if not self._hist:
            return None
        end = self._hist[-1].t_media
        grid = end - np.arange(self.frames)[::-1] / self.hz
        out = np.zeros((3, self.frames, 17, 2), np.float32)
        for m, pid in enumerate((id_a, id_b)):
            seq = [(p.t_media, q.kpts, q.conf) for p in self._hist for q in p.persons if q.track_id == pid]
            if len(seq) < 2:
                if m == 0:
                    return None
                continue
            ts = np.array([s[0] for s in seq])
            xy = np.stack([s[1] for s in seq])
            cf = np.stack([s[2] for s in seq])
            for v in range(17):
                out[0, :, v, m] = np.interp(grid, ts, xy[:, v, 0])
                out[1, :, v, m] = np.interp(grid, ts, xy[:, v, 1])
                out[2, :, v, m] = np.interp(grid, ts, cf[:, v], left=0.0)
        used = out[2].max((0, 1)) > 0
        body = out[:2][..., used]
        center = body[:, :, [L_SHO, R_SHO, L_HIP, R_HIP]].mean((1, 2, 3))
        torso = body[:, :, [L_SHO, R_SHO]].mean(2) - body[:, :, [L_HIP, R_HIP]].mean(2)
        scale = max(float(np.hypot(torso[0], torso[1]).mean()), 1e-3)
        out[:2][..., used] = (body - center[:, None, None, None]) / scale
        return out
