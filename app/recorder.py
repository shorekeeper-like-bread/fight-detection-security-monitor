"""Ring buffer số, quyết định lúc mở/đóng clip và ghi H.264. Module này không bao giờ cầm ảnh camera."""
from __future__ import annotations

import logging
import math
import os
import queue
import threading
import time
from bisect import bisect_right
from collections import deque
from dataclasses import dataclass, field, replace

import imageio_ffmpeg

from app.config import SettingsStore
from app.events import EventLog, new_id
from app.render import EVENT_NAMES, clip_frame
from app.types import AlertEvent, SkeletonPacket

log = logging.getLogger("recorder")

RING_S = 15.0
MAX_GAP_S = 0.3
# Mặc định x264 bỏ qua phần dư mờ ở vùng phẳng, để lại vệt sau cánh tay vung nhanh trên nền đen.
CLEAN_BLACK = "no-dct-decimate=1:no-fast-pskip=1:deadzone-inter=0:deadzone-intra=0:aq-mode=0:chroma-qp-offset=-6"


class RingBuffer:
    """Giữ 15 giây SkeletonPacket gần nhất. Chỉ chứa số, không chứa khung hình nào (bất biến B2)."""

    def __init__(self, seconds: float = RING_S):
        self.seconds = seconds
        self._d: deque[SkeletonPacket] = deque()

    def push(self, p: SkeletonPacket) -> None:
        if not isinstance(p, SkeletonPacket):
            raise TypeError("RingBuffer chỉ nhận SkeletonPacket")
        self._d.append(p)
        while p.t_media - self._d[0].t_media > self.seconds:
            self._d.popleft()

    def since(self, t: float) -> list[SkeletonPacket]:
        return [p for p in self._d if p.t_media >= t]

    def clear(self) -> None:
        self._d.clear()


@dataclass
class _Clip:
    id: str
    start: float
    trigger: float
    last_alarm: float
    packets: list[SkeletonPacket]
    events: list[str] = field(default_factory=list)
    title: str = ""


@dataclass
class ClipJob:
    clip_id: str
    packets: list[SkeletonPacket]
    start: float
    end: float
    title: str


class AlertManager:
    """Biến báo động thành sự kiện và clip. Chạy trong luồng xử lý chính."""

    def __init__(self, store: SettingsStore, events: EventLog, submit):
        self.store, self.events, self.submit = store, events, submit
        self.ring = RingBuffer()
        self._last_fight = -math.inf  # giờ máy, để video lặp lại không né được cooldown
        self._clear()

    def _clear(self) -> None:
        self.clip: _Clip | None = None
        self.fight: str | None = None  # sự kiện ẩu đả đang mở
        self._peak = 0.0
        self._pending = False
        self._prev_end = -math.inf
        self._was_alarm = False

    def reset(self) -> None:
        """Đổi nguồn hoặc video lặp: lưu nốt clip đang ghi rồi xoá bộ đệm."""
        if self.clip:
            self._close(self.clip.packets[-1].t_media)
        self._end_fight(time.time())
        self.ring.clear()
        self._clear()

    def update(self, pkt: SkeletonPacket, zones_fired: list[str], is_test: bool) -> list[str]:
        """Nhận một khung đã chấm điểm. Trả loại sự kiện mới mở, để hú còi."""
        cfg = self.store.current
        t = pkt.t_media
        self.ring.push(pkt)
        if self.clip:
            self.clip.packets.append(pkt)
        alarm = pkt.state == "alarm"
        opened = []

        if alarm:
            if self.clip:
                self.clip.last_alarm = t
            if not self._was_alarm:
                self._pending = True
            if self.fight and pkt.score > self._peak:
                self._peak = pkt.score
                self.events.change(self.fight, save=False, peak_score=round(self._peak, 1))
        elif self.fight:
            self._end_fight(pkt.t_wall)
        self._was_alarm = alarm

        if self._pending and pkt.t_wall - self._last_fight >= cfg.violence.cooldown_s:
            self._open_fight(pkt, is_test, back=t - cfg.clip.pre_s if alarm else self._prev_end)
            opened.append("fight")
        elif self._pending and self.clip:
            self._pending = False  # đang cooldown nhưng clip hiện tại vẫn ghi được vụ này

        for z in pkt.zone_states:
            if z.zone_id in zones_fired:
                self._open("zone", pkt, is_test, t - cfg.clip.pre_s, z.name)
                opened.append("zone")
            elif z.state == "alarm" and self.clip and self.clip.title == EVENT_NAMES["fight"]:
                self.clip.title = EVENT_NAMES["fight"] + " + " + EVENT_NAMES["zone"]

        self._maybe_close(pkt, is_test, opened)
        return opened

    def _open_fight(self, pkt: SkeletonPacket, is_test: bool, back: float) -> None:
        self._pending = False
        self._last_fight = pkt.t_wall
        self._peak = pkt.score
        self.fight = self._open("fight", pkt, is_test, back)
        if pkt.state != "alarm":
            self._end_fight(pkt.t_wall)

    def _open(self, kind: str, pkt: SkeletonPacket, is_test: bool, back: float, zone_name: str = "") -> str:
        t = pkt.t_media
        eid = new_id(kind, pkt.t_wall)
        if self.clip is None:
            pre = self.ring.since(max(back, self._prev_end, t - self.ring.seconds))
            self.clip = _Clip(eid, pre[0].t_media, t, t, pre, title=EVENT_NAMES[kind])
        else:
            self.clip.last_alarm = t
            if EVENT_NAMES[kind] not in self.clip.title:
                self.clip.title += " + " + EVENT_NAMES[kind]
        self.clip.events.append(eid)
        self.events.add(AlertEvent(eid, kind, pkt.t_wall, None, round(pkt.score, 1), zone_name, is_test,
                                   clip_id=self.clip.id))
        return eid

    def _end_fight(self, t_wall: float) -> None:
        if self.fight:
            self.events.change(self.fight, ended_at=t_wall)
            self.fight = None

    def _maybe_close(self, pkt: SkeletonPacket, is_test: bool, opened: list[str]) -> None:
        c, cfg = self.clip, self.store.current.clip
        if c is None:
            return
        t = pkt.t_media
        limit = c.start + cfg.max_s
        end = min(max(c.last_alarm + cfg.post_s, c.start + cfg.pre_s + cfg.post_s), limit)
        if t < end:
            return
        going_on = pkt.state == "alarm" and end >= limit
        self._close(end)
        if going_on:  # vụ việc chưa dứt: mở ngay clip nối tiếp, không để hở giây nào
            self._end_fight(pkt.t_wall)
            self._open_fight(pkt, is_test, back=end)
            opened.append("fight")

    def _close(self, end: float) -> None:
        c, self.clip = self.clip, None
        self._prev_end = end
        self.submit(ClipJob(c.id, c.packets, c.start, end, c.title))


def blend(a: SkeletonPacket, b: SkeletonPacket, t: float) -> SkeletonPacket:
    """Nội suy khung xương giữa hai gói theo thời gian thật."""
    gap = b.t_media - a.t_media
    if gap > MAX_GAP_S:
        return a if t - a.t_media <= MAX_GAP_S else replace(a, persons=(), pairs=())
    if gap <= 0:
        return a
    u = (t - a.t_media) / gap
    after = {p.track_id: p for p in b.persons}
    people = []
    for p in a.persons:
        n = after.get(p.track_id)
        people.append(p if n is None else replace(
            p, kpts=p.kpts * (1 - u) + n.kpts * u, conf=p.conf * (1 - u) + n.conf * u,
            box=tuple(x * (1 - u) + y * u for x, y in zip(p.box, n.box))))
    return replace(a, persons=tuple(people))


def write_clip(job: ClipJob, folder, fps: int, crf: int) -> None:
    """Vẽ lại clip từ số rồi mã hoá H.264. Ghi file tạm rồi đổi tên để giao diện không thấy file dở."""
    final = folder / f"{job.clip_id}.mp4"
    tmp = folder / f"{job.clip_id}.tmp.mp4"
    ts = [p.t_media for p in job.packets]
    wall0 = job.packets[0].t_wall - ts[0]
    frames = max(1, round((job.end - job.start) * fps))
    out = imageio_ffmpeg.write_frames(
        str(tmp), (1280, 720), pix_fmt_in="bgr24", pix_fmt_out="yuv420p", fps=fps, codec="libx264", quality=None,
        macro_block_size=None, ffmpeg_log_level="error",
        output_params=["-crf", str(crf), "-preset", "veryfast", "-x264-params", CLEAN_BLACK,
                       "-movflags", "+faststart", "-map_metadata", "-1",
                       "-threads", "4"])
    try:
        out.send(None)
        for n in range(frames):
            t = job.start + n / fps
            i = min(max(bisect_right(ts, t) - 1, 0), len(ts) - 1)
            a, b = job.packets[i], job.packets[min(i + 1, len(ts) - 1)]
            clock = time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(t + wall0))
            out.send(clip_frame(blend(a, b, t), job.title, clock).tobytes())
        out.close()
        os.replace(tmp, final)
    finally:
        out.close()
        tmp.unlink(missing_ok=True)


class ClipWriter:
    """Luồng ghi clip, tách khỏi luồng xử lý để không làm rớt khung hình."""

    def __init__(self, store: SettingsStore, events: EventLog):
        self.store, self.events = store, events
        self._q: queue.Queue[ClipJob | None] = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="recorder", daemon=True)
        self._thread.start()

    def submit(self, job: ClipJob) -> None:
        self._q.put(job)

    def _run(self) -> None:
        while (job := self._q.get()) is not None:
            cfg = self.store.current.clip
            ok = False
            try:
                write_clip(job, self.events.folder, cfg.fps, cfg.crf)
                ok = True
            except Exception:
                log.exception("Không ghi được clip %s", job.clip_id)
            self.events.finish_clip(job.clip_id, ok)
            try:
                self.events.cleanup(cfg)
            except OSError:
                log.exception("Lỗi khi dọn clip cũ")

    def close(self, timeout: float = 20) -> None:
        self._q.put(None)
        self._thread.join(timeout)
