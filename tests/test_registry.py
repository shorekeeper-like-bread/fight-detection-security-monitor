"""Plugin học sâu cắm được, hỏng thì tự tắt; trạng thái báo động có độ trễ khi ra."""
import time
from collections import deque

import numpy as np

from app.analyzers.base import SkeletonWindow, ViolenceAnomalyAnalyzer
from app.analyzers.registry import AlarmGate, AnalyzerHub
from app.pipeline import Pipeline
from app.types import AnalyzerOutput, PersonPose, SkeletonPacket
from app.watchdog import Watchdog
from tests.helpers import wait_for


def packet(t, ids=(1, 2)):
    people = []
    for i in ids:
        q = np.zeros((17, 2)) + [200.0 * i, 100]
        q[5:7, 1], q[11:13, 1] = 100, 200  # vai cách hông 100 px
        q[9, 0] += 50 * np.sin(t)
        people.append(PersonPose(i, q, np.full(17, 0.9), (0, 0, 10, 10)))
    return SkeletonPacket(t, time.time(), 1280, 720, tuple(people))


class Sample(ViolenceAnomalyAnalyzer):
    """Plugin mẫu: gom cửa sổ khung xương rồi trả điểm, giống cách cắm ST-GCN."""

    name = "mau"

    def __init__(self, score=90.0, delay=0.0, broken=False):
        self.window = SkeletonWindow()
        self.score, self.delay, self.broken = score, delay, broken
        self.shapes, self.resets = [], 0

    def reset(self):
        self.window.reset()
        self.resets += 1

    def update(self, pkt):
        if self.broken:
            raise RuntimeError("cố ý hỏng")
        time.sleep(self.delay)
        self.window.push(pkt)
        x = self.window.tensor(1, 2)
        self.shapes.append(None if x is None else x.shape)
        return AnalyzerOutput(self.score, (), {}, 0.0)


def feed(hub, until, timeout=6):
    t = [0.0]

    def step():
        t[0] += 1 / 30
        hub.update(packet(t[0]))
        return until()
    return wait_for(step, timeout)


def test_plugin_adds_to_score_and_resets():
    p = Sample()
    hub = AnalyzerHub([(p, 0.5)])
    feed(hub, lambda: hub.plugins[0].score == 90)
    assert hub.update(packet(99)).score == 45  # max(kinetic = 0, 0.5 x 90)
    assert (3, 48, 17, 2) in p.shapes
    hub.reset()
    wait_for(lambda: p.resets == 1)
    hub.close()
    assert not hub.plugins[0]._thread.is_alive()


def test_window_is_centered_and_scaled():
    w = SkeletonWindow()
    for i in range(120):
        w.push(packet(i / 30))
    x = w.tensor(1, 2)
    torso = x[1, :, 11, 0] - x[1, :, 5, 0]
    assert np.allclose(torso, 1, atol=1e-3)
    assert w.tensor(7) is None


def test_broken_or_slow_plugin_is_switched_off():
    broken, slow = AnalyzerHub([(Sample(broken=True), 1)]), AnalyzerHub([(Sample(delay=0.35), 1)])
    try:
        feed(broken, lambda: not broken.plugins[0].alive)
        feed(slow, lambda: not slow.plugins[0].alive)
        for hub in (broken, slow):
            assert hub.update(packet(99)).score == 0  # quay về kinetic, không giữ điểm cũ
    finally:
        broken.close()
        slow.close()


def test_alarm_gate():
    g = AlarmGate()

    def go(t, score, pair=None):
        return g.update(t, AnalyzerOutput(score, () if pair is None else ((1, 2, pair),), {}, 0.0), 75)
    assert go(0, 39)[0] == "normal"
    assert go(1, 40)[0] == "watch"
    assert go(2, 75, 75) == ("alarm", ((1, 2, 75),))
    assert go(3, 51, 30) == ("alarm", ((1, 2, 30),))  # vẫn trong khoảng giữ, cặp còn tô đỏ
    assert go(4, 45, 45)[0] == "alarm"
    assert go(4.9, 45, 45)[0] == "alarm"
    assert go(5.0, 60, 60)[0] == "alarm"  # lên lại thì đếm từ đầu
    assert go(5.1, 45, 45)[0] == "alarm"
    assert go(6.2, 45, 45) == ("watch", ())
    assert go(7, 10)[0] == "normal"


def test_sideways_camera_is_pointed_out():
    """Hình nằm ngang làm mô hình đọc sai tay chân rồi báo nhầm ẩu đả, nên trang phải nhắc xoay hình."""
    def hints(turned):
        p = Pipeline.__new__(Pipeline)
        p.pose, p._stamps, p._watch, p._stood, p._turned_at = None, deque(), deque(), 0, -1e9
        p.guard, p._began = Watchdog(None), None
        k = np.zeros((17, 2))
        k[[5, 6]], k[[11, 12]], k[[9, 10]] = [[80, 100], [140, 100]], [[90, 210], [130, 210]], [[70, 180], [150, 180]]
        if turned:
            k = k[:, ::-1].copy()
        for i in range(40):
            p._watch_quality(SkeletonPacket(i / 20, 0.0, 640, 480, (PersonPose(1, k, np.full(17, 0.9), (0, 0, 300, 300)),)))
        return p.hints()
    assert hints(False) == []
    assert len(hints(True)) == 1 and "Xoay 90°" in hints(True)[0]
