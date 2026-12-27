"""Báo khi camera mất tín hiệu hoặc bị che ống kính."""
import time
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from app import watchdog
from app.capture import edge_level, make_source
from app.config import SettingsStore
from app.events import EventLog
from app.pipeline import Pipeline
from app.watchdog import BLIND_EDGE, CLEAR_EDGE, Watchdog
from app.zones import ZoneManager
from tests.helpers import FakeCamera, FakePose, ListSink, make_video, wait_for


@pytest.fixture
def dog(tmp_path):
    now = SimpleNamespace(t=100.0)
    log = EventLog(tmp_path)
    news = []
    log.on_change = lambda kind, e: news.append(e["type"]) if kind == "new" else None
    return SimpleNamespace(w=Watchdog(log, lambda: now.t), now=now, log=log, news=news)


def run(d, seconds, fn):
    for _ in range(round(seconds * 2)):
        d.now.t += 0.5
        fn()


def test_short_dropout_is_ignored_and_long_one_reported_once(dog):
    lost, live = lambda: dog.w.status("reconnecting"), lambda: dog.w.status("live")
    run(dog, 5, lost), run(dog, 5, live)
    assert not dog.news
    run(dog, 40, lost)
    assert dog.news == ["lost"] and dog.log.list()[0]["ended_at"] is None
    run(dog, 1, live)
    e = dog.log.list()[0]
    assert e["ended_at"] and e["clip_status"] == "none"
    run(dog, 15, lost)  # hỏng lại ngay: mở lại sự cố cũ, không hú thêm
    assert dog.news == ["lost"] and dog.log.list()[0]["ended_at"] is None
    run(dog, 90, live), run(dog, 15, lost)
    assert dog.news == ["lost", "lost"]


def test_wrong_address_at_start_is_not_an_outage(dog):
    run(dog, 60, lambda: dog.w.status("connecting"))
    assert not dog.news


def test_covered_lens(dog):
    run(dog, 3, lambda: dog.w.picture(1, False)), run(dog, 1, lambda: dog.w.picture(30, False))
    run(dog, 30, lambda: dog.w.picture(1, True))  # còn thấy người
    assert not dog.news
    run(dog, 8, lambda: dog.w.picture(1, False))
    assert dog.news == ["cover"] and dog.w.covered
    run(dog, 0.5, lambda: dog.w.picture(30, False))
    assert dog.w.covered  # hé ra chớp nhoáng chưa tính là hết
    run(dog, 2, lambda: dog.w.picture(30, False))
    assert not dog.w.covered and dog.log.list()[0]["ended_at"]


def test_losing_signal_closes_cover_and_reset_closes_all(dog):
    run(dog, 8, lambda: dog.w.picture(1, False))
    run(dog, 15, lambda: dog.w.status("reconnecting"))
    assert dog.news == ["cover", "lost"] and not dog.w.covered
    dog.w.reset()
    assert all(e["ended_at"] for e in dog.log.list())


def test_deleted_event_does_not_swallow_the_next_outage(dog):
    lost = lambda: dog.w.status("reconnecting")
    run(dog, 15, lost), run(dog, 1, lambda: dog.w.status("live"))
    dog.log.delete(dog.log.list()[0]["id"])
    run(dog, 15, lost)
    assert dog.news == ["lost", "lost"]


def test_events_survive_restart(dog, tmp_path):
    run(dog, 15, lambda: dog.w.status("reconnecting"))
    assert [e["clip_status"] for e in EventLog(tmp_path).list()] == ["none"]


def shot(img, noise):
    img = img + np.random.default_rng(0).normal(0, noise, img.shape)
    return cv2.imdecode(cv2.imencode(".jpg", np.clip(img, 0, 255).astype(np.uint8), [1, 70])[1], 1)


def test_edge_level_tells_a_plain_room_from_a_covered_lens():
    y, x = np.mgrid[0:720, 0:1280].astype(np.float32)
    wall = np.full((720, 1280, 3), 170, np.float32)
    wall[600:] = 120
    assert edge_level(shot(wall, 3)) > 3 * CLEAR_EDGE
    assert edge_level(shot(wall * 0.15, 6)) >= CLEAR_EDGE  # phòng thiếu sáng, tường trơn
    for g in (x * 0, 20 + 60 * x / 1280, 10 + 50 * np.exp(-x / 300), 200 - 30 * y / 720, 90 + 10 * np.sin(x / 200)):
        for noise in (3, 8, 14):
            assert edge_level(shot(np.repeat(g[..., None], 3, 2), noise)) < BLIND_EDGE


@pytest.fixture
def pipe(tmp_path, monkeypatch):
    monkeypatch.setattr(watchdog, "LOST_S", 1.0)
    monkeypatch.setattr(watchdog, "COVER_S", 1.0)
    pose = FakePose()
    pose.track = lambda frame: []  # phòng trống
    p = Pipeline(SettingsStore(tmp_path / "s.json"), EventLog(tmp_path / "alerts"), ZoneManager(tmp_path / "z.json"),
                 ListSink(), lambda: pose)
    p.start()
    wait_for(lambda: p.pose is not None)
    yield p
    p.close()


def kinds(p):
    return [e["type"] for e in p.events.list()]


def test_real_stream_covered_then_cut(pipe):
    cam = FakeCamera()  # hình một màu, y như bị che
    pipe.open_source(make_source("url", cam.url))
    wait_for(lambda: kinds(pipe) == ["cover"])
    wait_for(lambda: any("bị che" in h for h in pipe.hints()))
    cam.close()
    wait_for(lambda: "lost" in kinds(pipe), 20)
    assert next(e for e in pipe.events.list() if e["type"] == "cover")["ended_at"]
    pipe.stop_source()
    assert all(e["ended_at"] for e in pipe.events.list())


def test_normal_picture_and_dark_video_stay_silent(pipe, tmp_path):
    cam = FakeCamera(noise=True, size=(64, 36))
    pipe.open_source(make_source("url", cam.url))
    wait_for(lambda: pipe.source_state()["status"] == "live")
    time.sleep(2.5)
    assert not kinds(pipe)
    pipe.open_source(make_source("file", make_video(tmp_path / "tối.mp4")))
    time.sleep(2.5)
    cam.close()
    assert not kinds(pipe)


def test_numbers_do_not_freeze_when_signal_is_lost(pipe):
    pipe.pose.track = FakePose(fight=False).track
    cam = FakeCamera(noise=True, size=(64, 36))
    pipe.open_source(make_source("url", cam.url))
    wait_for(lambda: pipe.snapshot()["persons"] == 2)
    cam.close()
    wait_for(lambda: pipe.source_state()["status"] == "reconnecting", 20)
    s = pipe.snapshot()
    assert (s["persons"], s["score"], s["state"], s["hints"]) == (0, 0.0, "normal", []) and s["size"]


def test_picture_without_anyone_is_pointed_out(pipe, monkeypatch):
    monkeypatch.setattr("app.pipeline.EMPTY_S", 1.5)
    cam = FakeCamera(noise=True, size=(64, 36))
    pipe.open_source(make_source("url", cam.url))
    told = lambda: any("chưa thấy người nào" in h for h in pipe.snapshot()["hints"])
    assert wait_for(told) > 1.4
    pipe.pose.track = FakePose(fight=False).track
    wait_for(lambda: not told())
    pipe.pose.track = lambda frame: []  # người đi khỏi là chuyện thường, không nhắc nữa
    time.sleep(2.5)
    assert not told()
    cam.close()
