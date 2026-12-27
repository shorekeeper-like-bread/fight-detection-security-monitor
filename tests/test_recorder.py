import dataclasses
import json
import time

import cv2
import imageio_ffmpeg
import numpy as np
import pytest

from app.config import Clip, SettingsStore
from app.events import EventLog, new_id
from app.recorder import AlertManager, ClipJob, ClipWriter, RingBuffer, write_clip
from app.types import AlertEvent, PersonPose, SkeletonPacket, ZoneState
from tests import synth

WALL = float(int(time.time()))


def packet(t, alarm=False, zone=None, x=0.0):
    people = []
    for i, dx in ((1, 0.0), (2, 1.5)):
        d = synth.detection(i, synth.Actor(2, dx + x, 1).keypoints()[0], np.full(17, 0.9))
        people.append(PersonPose(i, d.kpts, d.conf, d.box))
    zones = (ZoneState("z1", "Cửa", ((.4, .4), (.6, .4), (.6, .9)), zone, 2.0),) if zone else ()
    return SkeletonPacket(t, WALL + t, 1280, 720, tuple(people), 90 if alarm else 5, "alarm" if alarm else "normal",
                          ((1, 2, 90),) if alarm else (), zones)


@pytest.fixture
def rig(tmp_path):
    store, log, jobs = SettingsStore(tmp_path / "s.json"), EventLog(tmp_path / "alerts"), []
    return AlertManager(store, log, jobs.append), log, jobs


def drive(am, t0, t1, alarm=lambda t: False, zone=lambda t: None, fire=(), fps=20):
    opened, fire = [], sorted(fire)
    for i in range(int(t0 * fps), int(t1 * fps)):
        t = i / fps
        z = []
        if fire and t >= fire[0]:
            fire.pop(0)
            z = ["z1"]
        opened += [(k, t) for k in am.update(packet(t, alarm(t), "alarm" if z else zone(t)), z, False)]
    return opened


def test_ring_keeps_only_15_seconds_of_numbers():
    r = RingBuffer()
    for i in range(1000):
        r.push(packet(i / 20))
    ts = [p.t_media for p in r.since(0)]
    assert 14.9 <= ts[-1] - ts[0] <= 15
    with pytest.raises(TypeError):
        r.push(np.zeros((720, 1280, 3), np.uint8))


def test_clip_covers_5s_before_and_after(rig):
    am, log, jobs = rig
    drive(am, 0, 30, alarm=lambda t: 10 <= t < 12)
    assert len(jobs) == 1 and jobs[0].start == pytest.approx(5, abs=.1) and jobs[0].end == pytest.approx(17, abs=.1)
    e, = log.list()
    assert e["type"] == "fight" and e["ended_at"] == pytest.approx(WALL + 12, abs=.1) and e["peak_score"] == 90


def test_45s_fight_has_no_gap(rig):
    """A8"""
    am, _, jobs = rig
    drive(am, 0, 75, alarm=lambda t: 10 <= t < 55)
    assert len(jobs) == 2
    assert abs(jobs[0].end - jobs[1].start) <= 0.2
    assert jobs[0].start <= 5.1 and jobs[-1].end >= 59.9
    assert all(j.end - j.start <= 30.1 for j in jobs)


def test_fight_during_cooldown_is_not_lost(rig):
    am, log, jobs = rig
    am.store.patch({"violence": {"cooldown_s": 30}})
    opened = drive(am, 0, 70, alarm=lambda t: 10 <= t < 11 or 25 <= t < 26)
    assert [round(t) for _, t in opened] == [10, 40]
    assert jobs[1].start <= 25.1
    assert len(log.list()) == 2


def test_zone_records_one_clip_per_entry(rig):
    am, _, jobs = rig
    drive(am, 0, 60, zone=lambda t: "alarm" if t > 10 else None, fire=[10])
    assert len(jobs) == 1 and jobs[0].end - jobs[0].start == pytest.approx(10, abs=.1)


def test_simultaneous_fight_and_zone_share_clip(rig):
    am, log, jobs = rig
    drive(am, 0, 30, alarm=lambda t: 10 <= t < 12, fire=[11])
    assert len(jobs) == 1 and len(log.list()) == 2
    assert {e["clip_id"] for e in log.list()} == {jobs[0].clip_id}
    assert "ẨU ĐẢ" in jobs[0].title and "VÙNG CẤM" in jobs[0].title


def test_reset_saves_running_clip(rig):
    am, log, jobs = rig
    drive(am, 0, 11, alarm=lambda t: t >= 10)
    am.reset()
    assert len(jobs) == 1 and am.clip is None and am.ring.since(0) == []
    assert log.list()[0]["ended_at"]


def test_clip_duration_with_uneven_fps(tmp_path):
    """A7: khung vào dao động 8-30 fps, clip vẫn đúng độ dài và đúng định dạng."""
    folder = tmp_path / "thư mục có dấu"
    folder.mkdir()
    rng, t, ps = np.random.default_rng(1), 0.0, []
    while t < 10:
        ps.append(packet(t, 4 < t < 6, x=t / 5))
        t += 1 / rng.uniform(8, 30)
    cid = new_id("fight", WALL)
    t0 = time.perf_counter()
    write_clip(ClipJob(cid, ps, 0.0, 10.0, "ẨU ĐẢ"), folder, 25, 20)
    print(f"\nghi clip 10 s: {time.perf_counter() - t0:.2f} s, {(folder / f'{cid}.mp4').stat().st_size / 1e3:.0f} KB")
    assert [f.name for f in folder.iterdir()] == [f"{cid}.mp4"]
    r = imageio_ffmpeg.read_frames(str(folder / f"{cid}.mp4"))
    meta = next(r)
    r.close()
    assert abs(meta["duration"] - 10) <= 0.2 and meta["codec"] == "h264" and meta["pix_fmt"].startswith("yuv420p")
    assert meta["size"] == (1280, 720)
    # tốc độ đúng: vị trí người ở giây 8 của clip khớp vị trí lúc t = 8
    cap = cv2.VideoCapture(str(folder / f"{cid}.mp4"))
    xs = []
    for sec in (2, 8):
        cap.set(cv2.CAP_PROP_POS_MSEC, sec * 1000)
        ok, im = cap.read()
        assert ok
        xs.append(np.argwhere(im[250:650].max(2) > 90)[:, 1].mean())
    cap.release()
    assert xs[1] - xs[0] == pytest.approx(6 / 5 * synth.PX, abs=8)


def event(kind="fight", age_days=0.0, **kw):
    t = time.time() - age_days * 86400
    return AlertEvent(new_id(kind, t), kind, t, t + 3, 80, **{"clip_status": "ready", **kw})


def test_cleanup_keeps_pinned_and_deletes_oldest(tmp_path):
    log = EventLog(tmp_path)
    es = [event(age_days=40), event(age_days=39, pinned=True), event(age_days=3), event(age_days=2), event()]
    for e in es:
        (tmp_path / f"{e.id}.mp4").write_bytes(b"0" * 60_000_000)
        log.add(e)
    assert log.cleanup(Clip(max_gb=0.25)) == 1  # quá 30 ngày
    assert log.cleanup(Clip(max_gb=0.15)) == 2  # quá dung lượng
    left = {e["id"] for e in log.list()}
    assert left == {es[1].id, es[4].id} == {p.stem for p in tmp_path.glob("*.mp4")}


def test_log_survives_restart_and_bad_lines(tmp_path):
    log = EventLog(tmp_path)
    a, b = event(clip_status="recording"), event("zone", zone_name="Cửa sau")
    log.add(a)
    log.add(b)
    with open(tmp_path / "events.jsonl", "a", encoding="utf-8") as f:
        f.write("{dòng hỏng\n" + json.dumps({"id": "../../x", "type": "fight", "started_at": 0}) + "\n")
    log = EventLog(tmp_path)
    got = {e["id"]: e for e in log.list()}
    assert set(got) == {a.id, b.id} and all(e["clip_status"] == "failed" for e in got.values())
    assert log.clip_path("../../x") is None and log.clip_path(a.id) is None


def test_event_deleted_while_recording_leaves_no_file(tmp_path):
    store, log = SettingsStore(tmp_path / "s.json"), EventLog(tmp_path / "alerts")
    w = ClipWriter(store, log)
    am = AlertManager(store, log, w.submit)
    drive(am, 0, 12, alarm=lambda t: t >= 10)
    log.delete(log.list()[0]["id"])
    am.reset()
    w.close()
    assert list((tmp_path / "alerts").glob("*.mp4")) == []


def test_writer_marks_ready(tmp_path):
    store, log = SettingsStore(tmp_path / "s.json"), EventLog(tmp_path / "alerts")
    seen = []
    log.on_change = lambda kind, e: seen.append((kind, e.get("clip_status")))
    w = ClipWriter(store, log)
    am = AlertManager(store, log, w.submit)
    drive(am, 0, 20, alarm=lambda t: 6 <= t < 8)
    w.close()
    e, = log.list()
    assert e["clip_status"] == "ready" and log.clip_path(e["id"]).stat().st_size > 1000
    assert seen[0] == ("new", "recording") and seen[-1] == ("update", "ready")
    assert dataclasses.asdict(event())  # AlertEvent chuyển được sang JSON
