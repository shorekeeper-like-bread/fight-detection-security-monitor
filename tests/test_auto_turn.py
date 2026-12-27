"""Camera đặt nằm ngang thì phần mềm tự xoay cho đứng; người dùng đã tự xoay hoặc có người ngã thì không đụng vào."""
import time

import numpy as np
import pytest

from app.capture import make_source
from app.identity import RawDetection
from app.zones import turn
from tests.helpers import FakeCamera, wait_for
from tests.test_privacy import rig

STAND = np.array([[.5, .2]] * 5 + [[.55, .3], [.45, .3], [.6, .42], [.4, .42], [.6, .54], [.4, .54], [.54, .55],
                                   [.46, .55], [.54, .75], [.46, .75], [.54, .95], [.46, .95]])


class RoomPose:
    """Một người đứng yên trong phòng, nhìn qua camera bị xoay `camera` độ. Thấy đúng thứ mà hình đang hiện."""

    device_name, note = "giả", ""

    def __init__(self, camera, body=STAND):
        self.camera, self.body, self.pipe, self.after_turn = camera, body, None, 0

    def warmup(self, w, h):
        pass

    def reset(self):
        pass

    def track(self, frame):
        h, w = frame.shape[:2]
        g = self.pipe._grabber
        raw = turn(self.body, self.camera, False)
        q = np.array(turn(raw, g._rotate, g._mirror)) * [w, h]
        return [RawDetection(1, q, np.full(17, 0.9), (*q.min(0), *q.max(0)))]


@pytest.fixture
def room(tmp_path):
    cam, made = FakeCamera(size=(480, 480)), []

    def start(pose, **kw):
        p, _ = rig(tmp_path, pose)
        made.append(p)
        pose.pipe = p
        p.open_source(make_source("url", cam.url, **kw))
        wait_for(lambda: p.snapshot()["persons"] == 1)
        return p
    def bare(pose):
        p, sink = rig(tmp_path, pose)
        made.append(p)
        pose.pipe = p
        return p, sink
    start.url, start.rig = cam.url, bare
    yield start
    for p in made:
        p.close()
    cam.close()


def upright(p) -> bool:
    q = p._pkt.persons[0].kpts if p._pkt and p._pkt.persons else None
    return q is not None and q[11, 1] - q[5, 1] > abs(q[11, 0] - q[5, 0])


@pytest.mark.parametrize("camera, mirror", [(90, False), (270, False), (90, True), (270, True)])
def test_sideways_picture_turns_itself_upright(room, camera, mirror):
    p = room(RoomPose(camera), mirror=mirror)
    corner = [[.1, .1], [.5, .1], [.5, .3], [.1, .3]]
    p.zones.save([{"name": "Cửa", "points": corner}])
    before = p.zones._data["sources"]
    assert not upright(p)
    wait_for(lambda: p.source.rotate != 0 and upright(p), 6)
    assert p.source.rotate == (360 - camera) % 360 and p.source.mirror == mirror
    assert any("tự xoay" in h for h in p.snapshot()["hints"])
    assert p.zones._data["sources"] == before  # vùng cấm vẫn nằm đúng chỗ trong hình gốc
    assert p.zones.list()[0]["points"] != [tuple(x) for x in corner]
    time.sleep(3.5)
    assert p.source.rotate == (360 - camera) % 360  # xoay một lần rồi thôi
    # nối lại đúng camera này thì dùng luôn chiều đã xoay
    assert p.last_turn("url", room.url) == ((360 - camera) % 360, mirror)
    assert p.last_turn("url", "http://10.0.0.9/video") == (0, False)


def test_person_who_falls_does_not_turn_the_picture(room):
    pose = RoomPose(0)
    p = room(pose)
    time.sleep(1.5)
    pose.body = np.array(turn(STAND, 90, False))  # ngã nằm ngang
    time.sleep(4.5)
    assert p.source.rotate == 0
    assert any("nằm ngang" in h for h in p.snapshot()["hints"])


def test_choice_made_by_hand_is_kept(room):
    p = room(RoomPose(90))
    p.turn(180, False)
    time.sleep(4.5)
    assert p.source.rotate == 180


class LookingPose:
    """Đọc hình thật sự: nửa trên sáng là camera đúng chiều. Hình lộn ngược thì không thấy ai, như YOLO."""

    device_name, note = "giả", ""

    def __init__(self, blind=False):
        self.blind, self.calls = blind, 0

    def warmup(self, w, h):
        pass

    def reset(self):
        pass

    def track(self, frame):
        self.calls += 1
        h, w = frame.shape[:2]
        if self.blind or frame[:h // 3].mean() < frame[-h // 3:].mean():
            return []
        q = STAND * [w, h]
        return [RawDetection(1, q, np.full(17, 0.9), (*q.min(0), *q.max(0)))]


def half_video(path, bright_top):
    import imageio_ffmpeg
    img = np.zeros((240, 320, 3), np.uint8)
    img[:120] = 200
    img = img if bright_top else img[::-1]
    w = imageio_ffmpeg.write_frames(str(path), (320, 240), fps=20, macro_block_size=None, ffmpeg_log_level="error")
    w.send(None)
    for _ in range(600):
        w.send(img.tobytes())
    w.close()
    return str(path)


@pytest.fixture
def play(tmp_path):
    made = []

    def start(pose, bright_top, **kw):
        p, _ = rig(tmp_path, pose)
        made.append(p)
        p.open_source(make_source("file", half_video(tmp_path / "v.mp4", bright_top), **kw))
        wait_for(lambda: p.source_state()["status"] == "live" and p._pkt is not None)
        return p
    yield start
    for p in made:
        p.close()


@pytest.mark.parametrize("mirror", [False, True])
def test_upside_down_picture_turns_itself(play, mirror):
    p = play(LookingPose(), False, mirror=mirror)
    wait_for(lambda: p.source.rotate == 180, 9)
    wait_for(lambda: p.snapshot()["persons"] == 1)
    assert p.source.mirror == mirror and any("lộn ngược" in h for h in p.snapshot()["hints"])
    time.sleep(4)
    assert p.source.rotate == 180


def test_empty_room_is_not_turned_and_costs_little(play):
    pose = LookingPose(blind=True)
    p = play(pose, True)
    n, k = p._last_t, pose.calls
    time.sleep(6.5)
    assert p.source.rotate == 0
    assert pose.calls - k <= (p._last_t - n) * 20 + 6  # chỉ thêm khoảng một lần chạy mỗi 3 giây


def test_upside_down_choice_by_hand_is_kept(play):
    p = play(LookingPose(), False)
    p.turn(0, False)
    time.sleep(7)
    assert p.source.rotate == 0


@pytest.mark.parametrize("lying", [True, False])
def test_score_waits_for_the_turn_but_not_for_long(room, lying):
    """Hình nằm ngang có thể cho điểm sai trước khi kịp xoay. Người nằm thật thì 3 giây sau phải chấm lại."""
    from dataclasses import replace
    pose = RoomPose(0, np.array(turn(STAND, 90, False)) if lying else STAND)
    p, _ = room.rig(pose)
    p._auto_turn = lambda: None
    real = p.hub.update
    p.hub.update = lambda pkt: replace(real(pkt), score=99.0)
    t0 = time.monotonic()
    p.open_source(make_source("url", room.url))
    took = wait_for(lambda: p.snapshot()["state"] == "alarm", 8)
    first = p._seen_at - t0
    assert (took - first > 2.8) == lying and took - first < 4
