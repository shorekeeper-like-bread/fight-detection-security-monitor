import json

import numpy as np
import pytest

from app.config import ZoneCfg
from app.types import L_ANK, L_HIP, R_ANK, R_HIP, PersonPose, SkeletonPacket
from app.zones import ZoneManager, check_polygon, source_key, turn

SQUARE = [[0.4, 0.4], [0.6, 0.4], [0.6, 0.6], [0.4, 0.6]]
CFG = ZoneCfg()


def person(pid, foot, hip=(100, 100), foot_conf=0.9, ghost=False):
    k, c = np.full((17, 2), 50, np.float32), np.full(17, 0.9, np.float32)
    k[[L_ANK, R_ANK]], k[[L_HIP, R_HIP]] = foot, hip
    c[[L_ANK, R_ANK]] = foot_conf
    return PersonPose(pid, k, c, (0, 0, 100, 100), ghost)


def pkt(t, *people):
    return SkeletonPacket(t, t, 1000, 1000, people)


IN, OUT = (500, 500), (100, 900)


@pytest.fixture
def zm(tmp_path):
    z = ZoneManager(tmp_path / "zones.json")
    z.set_source("a", 0, False)
    z.save([{"name": "Cửa", "points": SQUARE}])
    return z


def run(zm, script, fps=15, t0=0.0, cooldown=12):
    """script: hàm t -> danh sách người. Trả các mốc báo động trong 60 giây."""
    fires, states = [], []
    for i in range(int(60 * fps)):
        t = t0 + i / fps
        people = script(t)
        if people is None:
            break
        s, f = zm.update(pkt(t, *people), CFG, cooldown)
        fires += [t] * len(f)
        states.append((t, s[0].state))
    return fires, states


def test_dwell_timing_and_single_alarm(zm):
    fires, states = run(zm, lambda t: None if t > 30 else [person(1, IN if t >= 1 else OUT)])
    assert len(fires) == 1 and abs(fires[0] - 3.0) <= 0.2
    assert dict(states)[2.0] == "occupied" and states[-1][1] == "alarm"


def test_short_loss_keeps_counter(zm):
    fires, _ = run(zm, lambda t: None if t > 5 else [] if 1.0 < t < 1.6 else [person(1, IN)])
    assert abs(fires[0] - 2.0) <= 0.2


def test_long_loss_resets_counter(zm):
    fires, _ = run(zm, lambda t: None if t > 6 else [] if 1.0 < t < 2.0 else [person(1, IN)])
    assert abs(fires[0] - 4.0) <= 0.2


def test_hip_inside_feet_outside_is_ignored(zm):
    assert run(zm, lambda t: None if t > 6 else [person(1, OUT, hip=IN)])[0] == []


def test_hip_used_when_feet_hidden(zm):
    assert len(run(zm, lambda t: None if t > 6 else [person(1, OUT, hip=IN, foot_conf=0.1)])[0]) == 1


def test_ghost_never_triggers(zm):
    assert run(zm, lambda t: None if t > 6 else [person(1, IN, ghost=True)])[0] == []


def test_reentry_rearms_and_respects_cooldown(zm):
    def script(t):
        return None if t > 40 else [person(1, OUT if 5 < t < 8 or 20 < t < 23 else IN)]
    fires, _ = run(zm, script)
    # vào lại ở giây 8, đủ 2 giây lúc 10 nhưng còn cooldown tới 14; vào lại ở 23 thì báo ở 25... sau cooldown 26
    assert [round(f) for f in fires] == [2, 14, 26]


def test_polygon_validation():
    with pytest.raises(ValueError):
        check_polygon(SQUARE[:2])
    with pytest.raises(ValueError):
        check_polygon([[0, 0], [1, 1], [1, 0], [0, 1]])
    with pytest.raises(ValueError):
        check_polygon([[0, 0], [0.05, 0], [0.05, 0.05]])
    with pytest.raises(ValueError):
        check_polygon([[0, 0], [float("nan"), 0], [1, 1]])


@pytest.mark.parametrize("rotate", [0, 90, 180, 270])
@pytest.mark.parametrize("mirror", [False, True])
def test_turn_matches_image_transform(rotate, mirror):
    img = np.zeros((40, 60), np.uint8)
    img[10, 45] = 255
    out = np.rot90(img, -rotate // 90)
    out = out[:, ::-1] if mirror else out
    y, x = np.argwhere(out == 255)[0]
    (tx, ty), = turn([(45.5 / 60, 10.5 / 40)], rotate, mirror)
    assert (tx * out.shape[1], ty * out.shape[0]) == pytest.approx((x + .5, y + .5))
    assert np.allclose(turn(turn(SQUARE, rotate, mirror), rotate, mirror, back=True), SQUARE)


def test_persist_per_source_and_reuse(tmp_path):
    path = tmp_path / "zones.json"
    z = ZoneManager(path)
    k1 = source_key("url", "http://admin:bimat@192.168.1.5:8080/video")
    z.set_source(k1, 90, True)
    saved = z.save([{"name": "Kho", "points": SQUARE}])
    assert "bimat" not in path.read_text("utf-8") and "192.168" not in path.read_text("utf-8")
    z = ZoneManager(path)
    z.set_source(k1, 90, True)
    assert np.allclose(z.list()[0]["points"], saved[0]["points"])
    z.set_source("khac", 0, False)
    assert z.list() == [] and len(z.previous()) == 1
    assert z.reuse_previous()[0]["name"] == "Kho"
    assert source_key("url", "http://192.168.1.5:8080/video") == k1


def test_broken_file_is_ignored(tmp_path):
    p = tmp_path / "zones.json"
    for text in ("{hỏng", "[]", json.dumps({"sources": 3})):
        p.write_text(text, "utf-8")
        assert ZoneManager(p).list() == []
