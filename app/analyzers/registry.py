"""Ghép bộ chấm điểm mặc định với plugin học sâu, và đổi điểm thành trạng thái báo động."""
from __future__ import annotations

import logging
import threading
import time
from collections import deque

from app.analyzers.base import ViolenceAnomalyAnalyzer
from app.analyzers.kinetic import KineticAnalyzer
from app.types import AnalyzerOutput, SkeletonPacket

log = logging.getLogger("analyzer")


class _PluginThread:
    """Chạy một plugin ở luồng riêng, 2 lần mỗi giây. Lỗi hoặc quá 300 ms ba lần liên tiếp thì tắt."""

    PERIOD_S, SLOW_MS, MAX_STRIKES = 0.5, 300.0, 3

    def __init__(self, plugin: ViolenceAnomalyAnalyzer, weight: float):
        self.plugin, self.weight = plugin, weight
        self.score, self.alive, self.strikes = 0.0, True, 0
        self._pending: deque[SkeletonPacket] = deque(maxlen=60)
        self._reset = False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=f"plugin-{plugin.name}", daemon=True)
        self._thread.start()

    def push(self, packet: SkeletonPacket) -> None:
        self._pending.append(packet)

    def reset(self) -> None:
        self._pending.clear()
        self.score, self._reset = 0.0, True

    def close(self) -> None:
        self._stop.set()
        self._thread.join(2)

    def _run(self) -> None:
        while self.alive and not self._stop.wait(self.PERIOD_S):
            start = time.perf_counter()
            try:
                if self._reset:
                    self._reset = False
                    self.plugin.reset()
                out = None
                while self._pending:
                    out = self.plugin.update(self._pending.popleft())
                    if (time.perf_counter() - start) * 1000 > self.SLOW_MS:
                        self._pending.clear()  # không để plugin chậm ôm cả hàng đợi
                if out is not None:
                    self.score = min(100.0, max(0.0, float(out.score)))
                ok = (time.perf_counter() - start) * 1000 <= self.SLOW_MS
            except Exception:
                log.exception("Plugin %s lỗi", self.plugin.name)
                ok = False
            self.strikes = 0 if ok else self.strikes + 1
            if self.strikes >= self.MAX_STRIKES:
                self.alive, self.score = False, 0.0
                log.error("Tắt plugin %s, tiếp tục bằng kinetic", self.plugin.name)


class AnalyzerHub:
    """Điểm cuối = max(kinetic, trọng số x plugin).

    Có mô hình học từ video thật (`learned`) thì nó quyết định cùng công thức: tự nó báo được, còn công thức chỉ
    được tính đủ điểm khi 2 giây gần đây mô hình cũng nghi từ AGREE trở lên. Công thức hay nhầm ôm, đập tay."""

    AGREE, MEMORY_S = 60.0, 2.0

    def __init__(self, plugins: list[tuple[ViolenceAnomalyAnalyzer, float]] | None = None,
                 learned: ViolenceAnomalyAnalyzer | None = None):
        self.kinetic, self.learned, self.use_learned = KineticAnalyzer(), learned, True
        self._recent: deque[tuple[float, float]] = deque()
        self.plugins = [_PluginThread(p, w) for p, w in plugins or []]

    def reset(self) -> None:
        self.kinetic.reset()
        self._recent.clear()
        if self.learned:
            self.learned.reset()
        for p in self.plugins:
            p.reset()

    def update(self, packet: SkeletonPacket) -> AnalyzerOutput:
        out = self.kinetic.update(packet)
        if self.learned and self.use_learned and not self.kinetic.solo:  # test 1 người chỉ dùng công thức
            out = self._agree(packet.t_media, out, self.learned.update(packet))
        extra = 0.0
        for p in self.plugins:
            if p.alive:
                p.push(packet)
                extra = max(extra, p.weight * p.score)
        if extra <= out.score:
            return out
        return AnalyzerOutput(min(100.0, extra), out.pairs, out.features, out.latency_ms)

    def _agree(self, t: float, rule: AnalyzerOutput, ai: AnalyzerOutput) -> AnalyzerOutput:
        self._recent.append((t, ai.score))
        while t - self._recent[0][0] > self.MEMORY_S:
            self._recent.popleft()
        half = 1.0 if max(s for _, s in self._recent) >= self.AGREE else 0.5
        pairs = {(a, b): half * s for a, b, s in rule.pairs}
        for i, j, s in ai.pairs:
            key = (min(i, j), max(i, j))
            pairs[key] = max(s, pairs.get(key, 0.0))
        return AnalyzerOutput(max(half * rule.score, ai.score), tuple((*k, s) for k, s in pairs.items()),
                              rule.features, rule.latency_ms + ai.latency_ms)

    def close(self) -> None:
        for p in self.plugins:
            p.close()


class AlarmGate:
    """Trạng thái BÌNH THƯỜNG / THEO DÕI / BÁO ĐỘNG có độ trễ khi ra, và danh sách cặp đang tô đỏ."""

    WATCH, RELEASE_GAP, RELEASE_S = 40.0, 25.0, 1.0

    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self.state = "normal"
        self.red: dict[tuple[int, int], float] = {}
        self._below: float | None = None

    def update(self, t: float, out: AnalyzerOutput, threshold: float) -> tuple[str, tuple]:
        if out.score >= threshold:
            self.state, self._below = "alarm", None
        elif self.state == "alarm" and out.score >= threshold - self.RELEASE_GAP:
            self._below = None
        elif self.state == "alarm":
            self._below = t if self._below is None else self._below
            if t - self._below >= self.RELEASE_S:
                self.state = "normal"
        if self.state != "alarm":
            self.state = "watch" if out.score >= self.WATCH else "normal"
            self.red.clear()
            return self.state, ()
        for a, b, s in out.pairs:
            if s >= 50 or (a, b) in self.red:
                self.red[(a, b)] = s
        return self.state, tuple((a, b, s) for (a, b), s in self.red.items())
