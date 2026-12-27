"""Còi dự phòng của máy tính và giữ máy không ngủ trong lúc giám sát."""
from __future__ import annotations

import ctypes
import logging
import sys
import threading

log = logging.getLogger("alarm")


class PcSiren:
    """Hú bằng loa máy tính khi không có tab trình duyệt nào phát được tiếng."""

    def __init__(self):
        self._busy = threading.Lock()

    def ring(self, times: int = 4) -> bool:
        """Hú không chặn luồng gọi. Đang hú thì bỏ qua."""
        if sys.platform != "win32" or not self._busy.acquire(blocking=False):
            return False
        threading.Thread(target=self._run, args=(times,), name="siren", daemon=True).start()
        return True

    def _run(self, times: int) -> None:
        import winsound
        try:
            for _ in range(times):
                winsound.Beep(960, 350)
                winsound.Beep(640, 350)
        except RuntimeError as e:
            log.warning("Loa máy tính không kêu được: %s", e)
        finally:
            self._busy.release()


class KeepAwake:
    """Gọi set() từ cùng một luồng: Windows gắn trạng thái này với luồng đã gọi."""

    CONTINUOUS, SYSTEM = 0x80000000, 0x00000001

    def __init__(self):
        self._on = False

    def set(self, on: bool) -> None:
        if on != self._on and sys.platform == "win32":
            ctypes.windll.kernel32.SetThreadExecutionState(self.CONTINUOUS | (self.SYSTEM if on else 0))
            self._on = on
