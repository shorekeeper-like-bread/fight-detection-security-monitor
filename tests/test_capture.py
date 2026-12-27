import time

import numpy as np
import pytest

from app.capture import CameraGrabberThread, SourceError, make_source, orient
from tests.helpers import FakeCamera, make_video, wait_for


@pytest.fixture
def grab():
    made = []

    def start(src, **kw):
        g = CameraGrabberThread(src)
        for k, v in kw.items():
            setattr(g, k, v)
        g.start()
        made.append(g)
        return g
    yield start
    for g in made:
        g.stop()


def frames(g, seconds):
    out, end = [], time.perf_counter() + seconds
    while time.perf_counter() < end:
        f = g.take(0.05)
        if f:
            out.append((f.t_media, f.epoch, f.bgr.shape, int(f.bgr.max()), f.repeat))
            with g._cond:  # khoá kho, kẻo luồng đọc lấy lại buffer này ghi khung kế tiếp trước khi kịp nhìn
                g.release(f)
                assert not f.bgr.any()  # B5
    return out


def test_address_rules():
    s = make_source("url", "admin:p%40ss@192.168.1.9:8080/video")
    assert (s.value, s.username, s.password) == ("http://192.168.1.9:8080/video", "admin", "p@ss")
    assert "p@ss" not in repr(s) + s.label and "***" in s.label
    assert s.open_url() == "http://admin:p%40ss@192.168.1.9:8080/video"
    for bad in ("file:///C:/x", "ftp://a/b", "", "http://"):
        with pytest.raises(SourceError):
            make_source("url", bad)
    for kind, bad in (("usb", "-1"), ("usb", "a"), ("file", "C:/khongco.mp4"), ("file", __file__), ("x", "1")):
        with pytest.raises(SourceError):
            make_source(kind, bad)


@pytest.mark.parametrize("rotate,k", [(0, 0), (90, -1), (180, 2), (270, 1)])
@pytest.mark.parametrize("mirror", [False, True])
def test_orient(rotate, k, mirror):
    src = np.random.default_rng(0).integers(0, 255, (6, 9, 3), np.uint8)
    want = np.rot90(src, k)
    want = want[:, ::-1] if mirror else want
    dst = np.zeros(want.shape, np.uint8)
    orient(src, dst, rotate, mirror)
    assert (dst == want).all()


def test_network_drop_and_recovery(grab):
    """A5: camera ngừng gửi hình thì báo trong 4 giây; camera sống lại thì có hình trong 3 giây."""
    cam = FakeCamera()
    g = grab(make_source("url", cam.url))
    wait_for(lambda: g.status == "live")
    cam.mute = True
    lost = wait_for(lambda: g.status == "reconnecting", 6)
    time.sleep(1)
    cam.mute = False
    g.take(0)
    back = wait_for(lambda: g.status == "live", 8)
    print(f"\nbáo mất sau {lost:.1f} s, có hình lại sau {back:.1f} s")
    cam.close()
    assert lost <= 4 and back <= 3


def test_camera_server_restart(grab):
    cam = FakeCamera()
    g = grab(make_source("url", cam.url))
    wait_for(lambda: g.status == "live")
    port = cam.port
    cam.close()
    wait_for(lambda: g.status == "reconnecting", 5)
    wait_for(lambda: "Start server" in g.message, 8)
    cam = FakeCamera(port=port)
    back = wait_for(lambda: g.status == "live", 8)
    cam.close()
    assert back <= 3.5


def test_wrong_password_is_explained(grab):
    cam = FakeCamera(auth="admin:dung mat@khau")
    bad = grab(make_source("url", cam.url, "admin", "sai"))
    wait_for(lambda: "mật khẩu" in bad.message, 8)
    good = grab(make_source("url", cam.url, "admin", "dung mat@khau"))
    wait_for(lambda: good.status == "live", 6)
    lost = grab(make_source("url", cam.url.replace("/video", "/x"), "admin", "dung mat@khau"))
    wait_for(lambda: "đuôi" in lost.message, 8)
    cam.close()


def test_only_newest_frame_is_kept(grab):
    cam = FakeCamera(fps=60)
    g = grab(make_source("url", cam.url))
    wait_for(lambda: g.status == "live")
    ages = []
    for _ in range(15):
        time.sleep(0.1)  # người dùng chậm hơn camera nhiều lần
        f = g.take(0.2)
        ages.append(time.perf_counter() - f.t_grab)
        g.release(f)
    cam.close()
    assert np.median(ages) < 0.05


def test_file_plays_at_real_speed_and_loops(grab, tmp_path):
    p = make_video(tmp_path / "đoạn thử.mp4")
    g = grab(make_source("file", p))
    got = frames(g, 3.2)
    first = [t for t, e, *_ in got if e == got[0][1]]
    assert len(first) >= 30 and first[-1] == pytest.approx(1.95, abs=0.11)
    second = [t for t, e, *_ in got if e != got[0][1]]
    assert second and second[0] < 0.2


def test_pause_stops_the_clock_and_can_repeat(grab, tmp_path):
    g = grab(make_source("file", make_video(tmp_path / "v.mp4")))
    frames(g, 0.5)
    g.playback("pause")
    frames(g, 0.2)
    assert frames(g, 0.5) == []
    g.poke()
    again = frames(g, 0.3)
    assert len(again) == 1 and again[0][4] and again[0][3] > 20
    g.turn(90, False)
    turned = frames(g, 0.3)
    assert turned[0][2] == (320, 240, 3) and turned[0][1] > again[0][1]
    g.playback("resume")
    after = frames(g, 0.3)
    assert after[0][0] - again[0][0] < 0.15


def test_file_end_then_restart(grab, tmp_path):
    g = grab(make_source("file", make_video(tmp_path / "v.mp4", 0.6)), loop=False)
    wait_for(lambda: g.status == "ended", 4)
    frames(g, 0.2)
    g.playback("restart")
    assert frames(g, 0.4)


def test_broken_video_is_reported(grab, tmp_path):
    p = tmp_path / "hong.mp4"
    p.write_bytes(b"khong phai video" * 50)
    g = grab(make_source("file", str(p)))
    wait_for(lambda: g.status == "error", 5)
