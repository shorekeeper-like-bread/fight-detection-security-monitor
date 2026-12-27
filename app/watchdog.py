"""Canh chính camera: báo khi mất tín hiệu hoặc ống kính bị che, để không ai tưởng nhầm là vẫn đang được giám sát.

Chỉ nhận con số và trạng thái, không cầm ảnh (bất biến B1).
"""
from __future__ import annotations

import time
from typing import Callable

from app.events import EventLog, new_id
from app.types import AlertEvent

LOST_S = 10.0  # mạng chớp vài giây thì camera tự nối lại, không cần báo
COVER_S = 5.0  # ai đó đi sát ống kính thì chỉ che một hai giây
CLEAR_S = 1.0
SAME_S = 60.0  # hỏng lại trong khoảng này thì tính là một lần, không hú còi thêm
BLIND_EDGE, CLEAR_EDGE = 4.0, 5.0  # cạnh rõ nhất trong hình: bị che 0-3, tường trơn trong phòng tối vẫn từ 6


class Watchdog:
    """Gọi từ luồng xử lý chính. Sự cố mới vào nhật ký như mọi cảnh báo khác, nên còi tự kêu."""

    def __init__(self, events: EventLog, clock: Callable[[], float] = time.monotonic):
        self.events, self._clock = events, clock
        self._open: dict[str, str] = {}  # loại -> sự kiện đang mở
        self._last: dict[str, tuple[str, float]] = {}  # loại -> (sự kiện vừa đóng, lúc đóng)
        self._since: dict[str, float] = {}
        self._clear_at: float | None = None

    @property
    def covered(self) -> bool:
        return "cover" in self._open

    def status(self, status: str) -> None:
        """Trạng thái của camera. "reconnecting" chỉ có sau khi đã từng có hình, nên gõ sai địa chỉ không bị tính."""
        if status == "live":
            self._ok("lost")
        elif status in ("error", "reconnecting"):
            self._bad("lost", 0.0 if status == "error" else LOST_S)
            self._ok("cover")

    def picture(self, edge: float, people: bool) -> None:
        """Độ rõ của hình đang nhận. Còn thấy người thì chắc chắn không bị che."""
        if edge < BLIND_EDGE and not people:
            self._clear_at = None
            self._bad("cover", COVER_S)
        elif edge >= CLEAR_EDGE or people:
            now = self._clock()
            if self._clear_at is None:
                self._clear_at = now
            if not self.covered or now - self._clear_at >= CLEAR_S:
                self._ok("cover")

    def reset(self) -> None:
        """Đổi hoặc dừng nguồn: đóng sự cố đang mở, nguồn mới tính lại từ đầu."""
        for kind in list(self._open):
            self._ok(kind)
        self._last.clear()
        self._since.clear()
        self._clear_at = None

    def _bad(self, kind: str, wait: float) -> None:
        now = self._clock()
        start = self._since.setdefault(kind, now)
        if kind in self._open or now - start < wait:
            return
        old, closed = self._last.pop(kind, ("", -1e9))
        if start - closed < SAME_S and self.events.change(old, ended_at=None):
            self._open[kind] = old
            return
        t = time.time() - (now - start)
        eid = new_id(kind, t)
        self._open[kind] = eid
        self.events.add(AlertEvent(eid, kind, t, clip_status="none"))

    def _ok(self, kind: str) -> None:
        self._since.pop(kind, None)
        eid = self._open.pop(kind, None)
        if eid:
            self._last[kind] = (eid, self._clock())
            self.events.change(eid, ended_at=time.time())
