"""Vòng xử lý chính (luồng T2): khung hình -> khung xương -> chấm điểm -> vùng cấm -> hiển thị và clip."""
from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque
from dataclasses import replace
from typing import Callable, Protocol

import numpy as np

from app.alarm import KeepAwake
from app.analyzers.registry import AlarmGate, AnalyzerHub
from app.capture import CameraGrabberThread, Frame, SourceConfig, edge_level
from app.config import SettingsStore
from app.events import EventLog
from app.filters import DisplaySmoother
from app.identity import IdentityKeeper
from app.pose import look_upside_down
from app.privacy import Privacy
from app.recorder import AlertManager, ClipWriter
from app.render import blank_frame, skeleton_frame
from app.types import L_HIP, L_SHO, L_WRI, MIN_CONF, R_HIP, R_SHO, R_WRI, SafeFrame, SkeletonPacket
from app.watchdog import Watchdog
from app.zones import ZoneManager, source_key

log = logging.getLogger("pipeline")

MODES = ("black", "align", "face")
MAX_ERRORS = 30
EMPTY_S = 10.0  # có hình chừng này giây mà chưa thấy ai thì nhắc kiểm tra camera
SETTLE_S = 3.0  # xem Pipeline._settling
FLIP_S, FLIP_HITS = 3.0, 3  # hình lộn ngược: xem Pipeline._try_flip
LOOK_S = 0.5  # nhịp kiểm ống kính có bị che không
TURN_S, TURN_SHARE, STOOD = 2.0, 0.8, 20  # tự xoay hình: xem Pipeline._auto_turn


class Sink(Protocol):
    """Nơi nhận kết quả đã ẩn danh. Máy chủ web cài đặt giao diện này."""

    def frame(self, f: SafeFrame) -> None: ...
    def telemetry(self, data: dict) -> None: ...


def standing(kpts: np.ndarray, conf: np.ndarray, need: float = MIN_CONF) -> bool:
    """Vai nằm trên hông, nghiêng không quá 45 độ."""
    torso = [L_SHO, R_SHO, L_HIP, R_HIP]
    if float(conf[torso].min()) < need:
        return False
    dx, dy = kpts[L_SHO] + kpts[R_SHO] - kpts[L_HIP] - kpts[R_HIP]
    return bool(dy < -abs(dx))


class Pipeline(threading.Thread):
    def __init__(self, store: SettingsStore, events: EventLog, zones: ZoneManager, sink: Sink,
                 load_pose: Callable[[], object], hub: AnalyzerHub | None = None):
        super().__init__(name="pipeline", daemon=True)
        self.store, self.events, self.zones, self.sink = store, events, zones, sink
        self.hub = hub or AnalyzerHub()
        self.writer = ClipWriter(store, events)
        self.alerts = AlertManager(store, events, self.writer.submit)
        self.gate, self.keeper, self.privacy = AlarmGate(), IdentityKeeper(), Privacy()
        self.smoother = DisplaySmoother()
        self.guard, self._looked = Watchdog(events), 0.0
        self.pose = None
        self.pose_error = ""
        self._load_pose = load_pose
        self._grabber: CameraGrabberThread | None = None
        self._final: tuple[str, str] = ("stopped", "")  # trạng thái khi không có grabber
        self._cmd: queue.SimpleQueue[Callable[[], None]] = queue.SimpleQueue()
        self._source_lock = threading.Lock()
        self._halt = threading.Event()
        self._awake = KeepAwake()
        self.mode, self._mode_end = "black", 0.0
        self.solo, self._solo_end = False, 0.0
        self._pkt: SkeletonPacket | None = None
        self._epoch: int | None = None
        self._size: tuple | None = None
        self._last_t = -1.0
        self._stamps: deque[float] = deque()
        self._delay: deque[float] = deque(maxlen=60)
        self._watch: deque[tuple[float, float, float, float, float]] = deque()
        self._sent = 0.0
        self._errors = 0
        self._turns: dict[str, tuple[int, bool]] = {}  # chiều xoay đã dùng của từng nguồn
        self._by_hand: set[str] = set()  # nguồn mà người dùng đã tự xoay: không tự xoay nữa
        self._stood = 0  # số lần thấy người đứng thẳng từ lúc mở nguồn
        self._turned_at = -1e9
        self._flips, self._flip_at = 0, 0.0
        self._seen_at: float | None = None  # lúc thấy người lần đầu từ khi mở nguồn
        self._began: float | None = None  # lúc có hình đầu tiên từ khi mở nguồn

    # ---- lệnh, gọi từ luồng khác ----
    def _do(self, fn: Callable[[], None]) -> None:
        self._cmd.put(fn)

    @property
    def source(self) -> SourceConfig | None:
        g = self._grabber
        return g.src if g else None

    def last_turn(self, kind: str, value: str) -> tuple[int, bool]:
        """Chiều xoay, lật đã dùng lần trước cho nguồn này; nguồn mới thì để nguyên hình."""
        return self._turns.get(source_key(kind, value), (0, False))

    def open_source(self, src: SourceConfig) -> None:
        with self._source_lock:
            self._detach()
            g = CameraGrabberThread(src)
            key = source_key(src.kind, src.value)
            self.zones.set_source(key, src.rotate, src.mirror)
            self._turns[key] = (src.rotate, src.mirror)
            done = threading.Event()

            def attach():
                self._safe_defaults()
                self.guard.reset()
                self._grabber = g
                self._epoch = None
                self._stood, self._turned_at = 0, -1e9
                self._flips, self._flip_at, self._seen_at, self._began = 0, 0.0, None, None
                g.start()
                done.set()
            self._do(attach)
            done.wait(5)  # để lệnh gọi ngay sau đó (xoay hình, vẽ vùng) thấy nguồn mới

    def stop_source(self) -> None:
        with self._source_lock:
            self._detach()
            self.zones.set_source(None, 0, False)

    def _detach(self, status: tuple[str, str] = ("stopped", "")) -> None:
        g = self._grabber
        if g is None:
            return
        done = threading.Event()

        def drop():
            if self._grabber is g:
                self._grabber, self._final = None, status
                self._reset_state()
                self._safe_defaults()
                self.guard.reset()
                self._pkt = None
                self.sink.frame(blank_frame())
            done.set()
        self._do(drop)
        done.wait(5)
        g.stop()

    def turn(self, rotate: int, mirror: bool) -> None:
        """Người dùng tự xoay. Từ đó phần mềm không tự xoay nguồn này nữa."""
        g = self._grabber
        if g is not None:
            self._by_hand.add(source_key(g.src.kind, g.src.value))
            self._turned_at = -1e9
            self._apply_turn(g, rotate, mirror)

    def _apply_turn(self, g: CameraGrabberThread, rotate: int, mirror: bool) -> None:
        g.src = replace(g.src, rotate=rotate, mirror=mirror)
        key = source_key(g.src.kind, g.src.value)
        self._turns[key] = (rotate, mirror)
        self.zones.set_source(key, rotate, mirror)
        g.turn(rotate, mirror)

    def playback(self, action: str, value: bool = True) -> None:
        g = self._grabber
        if g is not None and g.src.kind == "file":
            g.playback(action, value)

    def set_mode(self, mode: str) -> None:
        if mode not in MODES:
            raise ValueError(mode)
        self._do(lambda: self._change_mode(mode))

    def redraw(self) -> None:
        """Vẽ lại khung đang tạm dừng, để đổi cài đặt hiển thị thấy ngay."""
        g = self._grabber
        if g is not None:
            g.poke()

    def set_solo(self, on: bool) -> None:
        self._do(lambda: self._change_solo(on))

    def close(self) -> None:
        """Đóng camera, ghi nốt clip dở rồi dừng hẳn."""
        with self._source_lock:
            self._detach()
        self._halt.set()
        if self.is_alive():
            self.join(3)
        self.hub.close()
        self.writer.close()

    # ---- bên trong luồng T2 ----
    def _change_mode(self, mode: str) -> None:
        self.mode = mode
        self._mode_end = time.monotonic() + self.store.current.ui.align_timeout_s
        if mode == "black" and self._pkt is not None:
            self.sink.frame(skeleton_frame(self._pkt))
        elif self._grabber is not None:
            self._grabber.poke()
        self._sent = 0

    def _change_solo(self, on: bool) -> None:
        self.solo = on
        self._solo_end = time.monotonic() + self.store.current.ui.solo_timeout_s
        self.hub.kinetic.set_solo(on)
        self._sent = 0

    def _safe_defaults(self) -> None:
        """Đổi nguồn hay khởi động lại đều về nền đen và tắt Test 1 người (bất biến B6)."""
        self.mode = "black"
        if self.solo:
            self._change_solo(False)

    def _reset_state(self) -> None:
        self.alerts.reset()
        for part in (self.hub, self.gate, self.keeper, self.privacy, self.smoother, self.zones):
            part.reset()
        if self.pose is not None:
            self.pose.reset()
        self._stamps.clear()
        self._delay.clear()
        self._watch.clear()
        self._last_t = -1.0

    def _load(self) -> None:
        try:
            pose = self._load_pose()
        except Exception as e:
            log.exception("Không nạp được mô hình")
            text = str(e) if isinstance(e, (FileNotFoundError, ValueError)) else "Chạy lại setup.bat để sửa."
            self.pose_error = f"Không nạp được mô hình AI. {text}"
            return

        def ready():
            self.pose = pose
        self._do(ready)

    def run(self) -> None:
        threading.Thread(target=self._load, name="load-model", daemon=True).start()
        while not self._halt.is_set():
            try:
                while True:
                    self._cmd.get_nowait()()
            except queue.Empty:
                pass
            except Exception:
                log.exception("Lệnh từ giao diện hỏng")
            self._expire()
            g = self._grabber
            self._awake.set(g is not None and g.status in ("live", "connecting", "reconnecting") and not g.paused)
            f = g.take(0.05) if g else None
            if g is None:
                self._halt.wait(0.05)
            if f is not None:
                try:
                    self._step(f)
                    self._errors = 0
                except Exception:
                    self._errors += 1
                    log.exception("Lỗi khi xử lý một khung hình (%d liên tiếp)", self._errors)
                    self.sink.frame(blank_frame())
                finally:
                    g.release(f)
                if self._errors >= MAX_ERRORS:
                    self._errors = 0
                    self._fail(g)
            elif g is not None and g.status in ("ended", "reconnecting", "error") and self.alerts.clip:
                self.alerts.reset()  # không còn hình mới: lưu nốt clip đang ghi
            if g is not None and g is self._grabber and g.src.kind != "file":
                self.guard.status(g.status)
            self._telemetry()
        self._awake.set(False)

    def _fail(self, g: CameraGrabberThread) -> None:
        self._grabber = None
        self._final = ("error", "Xử lý hình bị lỗi liên tục nên đã dừng. Bấm Kết nối để thử lại; vẫn lỗi thì xem logs/app.log.")
        self._reset_state()
        self._safe_defaults()
        self.guard.status("error")
        threading.Thread(target=g.stop, daemon=True).start()

    def _expire(self) -> None:
        now = time.monotonic()
        if self.mode != "black" and now >= self._mode_end:
            self._change_mode("black")
        if self.solo and now >= self._solo_end:
            self._change_solo(False)

    def _step(self, f: Frame) -> None:
        if self.pose is None:
            return
        h, w = f.bgr.shape[:2]
        if f.epoch != self._epoch or (w, h) != self._size:
            self._reset_state()
            self._epoch, self._size = f.epoch, (w, h)
            if self.pose.warmup(w, h):
                return  # khung này đã cũ khoảng 2 giây, tính từ khung mới nhất trở đi
        elif f.repeat and self._pkt is not None:
            self._show(f)
            return
        if f.t_media <= self._last_t:
            return
        self._last_t = f.t_media

        cfg = self.store.current
        persons = tuple(self.keeper.update(f.t_media, self.pose.track(f.bgr)))
        raw = SkeletonPacket(f.t_media, time.time(), w, h, persons)
        self.hub.kinetic.configure(cfg.violence.speed_sensitivity_pct, cfg.violence.proximity_pct)
        self.hub.use_learned = cfg.violence.learned
        out = self.hub.update(raw)
        if self._began is None:
            self._began = time.monotonic()
        if self._seen_at is None and persons:
            self._seen_at = time.monotonic()
        if self._settling():
            out = replace(out, score=0.0, pairs=())
        state, pairs = self.gate.update(f.t_media, out, cfg.violence.threshold_pct)
        zone_states, fired = self.zones.update(raw, cfg.zone, cfg.violence.cooldown_s)
        smooth = tuple(replace(p, kpts=self.smoother(p.track_id, f.t_media, p.kpts, p.conf)) for p in persons)
        self._pkt = replace(raw, persons=smooth, score=out.score, state=state, pairs=pairs, zone_states=zone_states)
        self.alerts.update(self._pkt, fired, self.solo)
        self._show(f)

        now = time.perf_counter()
        self._stamps.append(now)
        while now - self._stamps[0] > 2:
            self._stamps.popleft()
        self._delay.append((now - f.t_grab) * 1000)
        g = self._grabber
        if g is not None and g.src.kind != "file" and now - self._looked >= LOOK_S:
            self._looked = now
            self.guard.picture(edge_level(f.bgr), any(not p.is_ghost for p in persons))
        self._watch_quality(raw)
        self._auto_turn()
        self._try_flip(f)

    def _settling(self) -> bool:
        """Vừa mở camera mà mọi người nằm ngang: chờ _auto_turn quyết định đã, vì hình nghiêng hay cho điểm sai.

        Chỉ chờ SETTLE_S giây từ lúc thấy người đầu tiên, để vẫn báo khi có người vật nhau dưới đất.
        """
        g, now = self._grabber, time.monotonic()
        if g is None or self._stood >= STOOD or source_key(g.src.kind, g.src.value) in self._by_hand:
            return False
        if self._seen_at is None or now - self._seen_at >= SETTLE_S:
            return False
        return not self._watch or sum(abs(x[4]) for x in self._watch) / len(self._watch) > 0.5

    def _auto_turn(self) -> None:
        """Camera đặt nằm ngang thì tự xoay hình cho đứng, vì để vậy mô hình đọc sai tay chân rồi báo nhầm.

        Chỉ làm khi từ lúc mở nguồn chưa thấy ai đứng thẳng. Đã từng thấy người đứng thì hình đúng chiều rồi,
        người nằm sau đó là ngã hoặc đang vật nhau dưới đất.
        """
        g, w = self._grabber, self._watch
        if g is None or self._stood >= STOOD or len(w) < 15 or w[-1][0] - w[0][0] < TURN_S:
            return
        if source_key(g.src.kind, g.src.value) in self._by_hand:
            return
        side = sum(x[4] for x in w) / len(w)  # +1: mọi đầu ở bên phải, -1: mọi đầu ở bên trái
        if abs(side) < TURN_SHARE:
            return
        step = 90 if (side < 0) != g.src.mirror else 270  # lật ngang làm sau khi xoay nên đảo chiều
        self._apply_turn(g, (g.src.rotate + step) % 360, g.src.mirror)
        self._turned_at = time.monotonic()
        self._watch.clear()
        log.info("Hình nằm ngang, đã tự xoay thành %d độ", g.src.rotate)

    def _try_flip(self, f: Frame) -> None:
        """Camera gắn lộn ngược thì mô hình gần như không thấy ai, nên lâu lâu thử nhìn hình lật 180 độ.

        Chỉ thử khi từ lúc mở nguồn chưa thấy ai đứng thẳng và trong hình không có ai đang đứng hay nằm ngang.
        """
        g, now = self._grabber, time.monotonic()
        if g is None or self._stood >= STOOD or now < self._flip_at or source_key(g.src.kind, g.src.value) in self._by_hand:
            return
        self._flip_at = now + (1.0 if self._flips else FLIP_S)
        upside = lambda p: standing(-p.kpts, p.conf)
        if not all(p.is_ghost or upside(p) for p in self._pkt.persons):
            self._flips = 0
            return
        found = any(standing(p.kpts, p.conf, 0.5) for p in look_upside_down(self.pose, f.bgr))
        self._flips = self._flips + 1 if found else 0
        if self._flips < FLIP_HITS:
            return
        self._flips = 0
        self._apply_turn(g, (g.src.rotate + 180) % 360, g.src.mirror)
        self._turned_at = time.monotonic()
        self._watch.clear()
        log.info("Hình lộn ngược, đã tự xoay thành %d độ", g.src.rotate)

    def _show(self, f: Frame) -> None:
        if self.mode == "black":
            self.sink.frame(skeleton_frame(self._pkt))
            return
        try:
            ui = self.store.current.ui
            self.sink.frame(self.privacy.render(f.bgr, self._pkt, self.mode, ui.sharpen_pct if ui.sharpen else 0))
        except Exception:
            log.exception("Ẩn danh hỏng, phát khung đen")
            self.sink.frame(blank_frame())

    # ---- số liệu gửi ra giao diện ----
    @property
    def fps(self) -> float:
        s = self._stamps
        if len(s) < 2 or time.perf_counter() - s[-1] > 1:
            return 0.0
        return (len(s) - 1) / max(s[-1] - s[0], 1e-3)

    def _watch_quality(self, pkt: SkeletonPacket) -> None:
        """Đo điều kiện quan sát trong 4 giây gần nhất để gợi ý cách đặt camera."""
        t = pkt.t_media
        for p in pkt.persons:
            if p.is_ghost or float(p.conf[[L_SHO, R_SHO]].max()) < MIN_CONF:
                continue
            q, c = p.kpts, p.conf
            hip = float(c[[L_HIP, R_HIP]].max()) >= MIN_CONF
            dx, dy = (q[L_SHO] + q[R_SHO] - q[L_HIP] - q[R_HIP]) / 2
            size = float(np.hypot(dx, dy)) if hip else 999.0
            lying = float(np.sign(dx)) if hip and abs(dx) > abs(dy) else 0.0  # đầu ở bên phải +1, bên trái -1
            self._stood += bool(hip and dy < -abs(dx))
            self._watch.append((t, size, float(hip), float((c[[L_WRI, R_WRI]] >= MIN_CONF).mean()), lying))
        while self._watch and t - self._watch[0][0] > 4:
            self._watch.popleft()

    def hints(self) -> list[str]:
        out = []
        if self.pose is not None and self.pose.note:
            out.append(self.pose.note)
        if self.guard.covered:
            out.append("Ống kính bị che hoặc phòng quá tối nên không thấy gì. Kiểm tra camera, bật thêm đèn.")
        elif self._began is not None and self._seen_at is None and time.monotonic() - self._began > EMPTY_S:
            out.append("Camera có hình nhưng chưa thấy người nào. Nếu đang có người trước camera: mở nắp che ống kính, bật đèn, "
                       "rồi bấm Làm mờ nền để xem camera đang quay về đâu.")
        if time.monotonic() - self._turned_at < 30:
            out.append("Hình bị nằm ngang hoặc lộn ngược nên phần mềm đã tự xoay cho đứng. Nếu chưa đúng, bấm Xoay 90°.")
        if len(self._stamps) > 10 and 0 < self.fps < 12:
            out.append("Hình đang chậm dưới 12 khung mỗi giây nên dễ bỏ sót. Đóng bớt chương trình nặng, giảm độ phân giải "
                       "trên điện thoại, hoặc đổi sang cáp USB.")
        if len(self._watch) >= 15:
            a = np.array(self._watch)
            if np.abs(a[:, 4]).mean() > 0.6:
                out.append("Mọi người trong hình đang nằm ngang. Nếu camera bị xoay thì bấm Xoay 90° tới khi hình đứng thẳng, "
                           "để vậy sẽ báo nhầm ẩu đả.")
            if np.median(a[:, 1]) < 45:
                out.append("Người trong hình quá nhỏ. Đưa camera lại gần, cách khoảng 3 tới 6 mét.")
            if a[:, 2].mean() < 0.5:
                out.append("Không thấy hông và chân. Lùi camera hoặc chúc xuống để thấy cả người.")
            if a[:, 3].mean() < 0.5:
                out.append("Tay bị mờ hoặc bị che quá nửa thời gian. Bật thêm đèn hoặc đổi góc đặt camera.")
        return out

    def source_state(self) -> dict:
        g = self._grabber
        if g is None:
            return {"status": self._final[0], "message": self._final[1], "label": "", "type": None}
        return {"status": g.status, "message": g.message, "label": g.src.label, "type": g.src.kind,
                "rotate": g.src.rotate, "mirror": g.src.mirror, "paused": g.paused, "loop": g.loop}

    def snapshot(self) -> dict:
        p, now = self._pkt, time.monotonic()
        g = self._grabber
        live = p is not None and g is not None
        fresh = live and g.status in ("live", "ended")  # mất tín hiệu thì không giữ số của khung cuối
        return {
            "type": "telemetry", "t": round(time.time(), 3), "fps": round(self.fps, 1),
            "latency_ms": round(float(np.median(self._delay)), 1) if self._delay else 0.0,
            "device": self.pose.device_name if self.pose is not None else "",
            "model_loaded": self.pose is not None, "model_error": self.pose_error,
            "persons": sum(not q.is_ghost for q in p.persons) if fresh else 0,
            "score": round(p.score, 1) if fresh else 0.0, "state": p.state if fresh else "normal",
            "size": [p.width, p.height] if live else None,
            "mode": self.mode, "mode_seconds_left": max(0, round(self._mode_end - now)) if self.mode != "black" else 0,
            "learned": self.hub.learned is not None,
            "solo": self.solo, "solo_seconds_left": max(0, round(self._solo_end - now)) if self.solo else 0,
            "source": self.source_state(),
            "zones": [{"id": z.zone_id, "state": z.state, "dwell": round(z.dwell, 1)}
                      for z in (p.zone_states if fresh else ())],
            "hints": self.hints() if fresh else [],
        }

    def _telemetry(self) -> None:
        now = time.perf_counter()
        if now - self._sent >= 0.095:
            self._sent = now
            self.sink.telemetry(self.snapshot())
