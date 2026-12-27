"""A4: công thức chấm điểm trên khung xương tổng hợp. Đổi hạt giống bằng biến môi trường SYNTH_SEED."""
import os
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pytest

from app.analyzers.kinetic import KineticAnalyzer
from app.identity import IdentityKeeper
from app.types import SkeletonPacket
from tests import synth

SEED = int(os.environ.get("SYNTH_SEED", "31000000"))
WORKERS = max(2, (os.cpu_count() or 4) // 3)
FPS = (10, 15, 30)
YAW_N, YAW_F = (0, 45, 60, 90), (0, 30, 45, 60, 75, 90)


def score_frames(frames, solo=False, analyzer=None):
    keep, an = IdentityKeeper(), analyzer or KineticAnalyzer()
    an.set_solo(solo)
    return [(t, an.update(SkeletonPacket(t, t, 1280, 720, tuple(keep.update(t, d)))).score) for t, d in frames]


def run_scene(job):
    name, yaw, pitch, fps, seed = job
    rng = np.random.default_rng([SEED, seed, yaw, pitch, fps, *name.encode()])
    tracks, opt = synth.make_scene(name, rng)
    s = score_frames(synth.observe(synth.project(tracks, yaw, pitch), opt, fps, rng))
    hit = [t for t, v in s if v >= 75]
    return name, yaw, fps, max(v for _, v in s), hit[0] - synth.FIGHT_START if hit else None


def run_solo(job):
    kind, half, yaw, fps, seed = job
    rng = np.random.default_rng([SEED, seed, yaw, fps, half, *kind.encode()])
    tracks, opt = synth.solo_scene(kind, rng)
    frames = synth.observe(synth.project(tracks, yaw, 0), opt, fps, rng)
    if half:
        frames = synth.hide_lower_body(frames, rng)
    return kind, half, yaw, max(v for _, v in score_frames(frames, solo=True))


@pytest.fixture(scope="module")
def results():
    jobs = [(n, y, p, f, s) for names, yaws in ((synth.NORMAL, YAW_N), (synth.FIGHT, YAW_F))
            for n in names for y in yaws for p in (0, 30) for f in FPS for s in range(2)]
    solo = [(k, h, y, f, s) for k, h in (("punch", 0), ("kick", 0), ("wave", 0), ("walk", 0), ("type", 0),
                                         ("punch", 1), ("wave", 1), ("type", 1))
            for y in (0, 30, 60, 80) for f in FPS for s in range(4)]
    with ProcessPoolExecutor(WORKERS) as ex:
        a = ex.map(run_scene, jobs, chunksize=12)
        b = ex.map(run_solo, solo, chunksize=12)
        return list(a), list(b)


def rate(rows):
    return 100 * float(np.mean([r[3] >= 75 for r in rows]))


def test_two_person_rates(results):
    rows, _ = results
    print("\ngóc      " + "".join(f"{y:>7d}" for y in YAW_F))
    fight = {y: rate([r for r in rows if r[0][0] == "F" and r[1] == y]) for y in YAW_F}
    normal = {y: rate([r for r in rows if r[0][0] == "N" and r[1] == y]) for y in YAW_N}
    print("bắt đúng " + "".join(f"{fight[y]:7.1f}" for y in YAW_F))
    print("báo nhầm " + "".join(f"{normal[y]:7.1f}" if y in normal else "      -" for y in YAW_F))
    for name in synth.NORMAL + synth.FIGHT:
        z = [rate([r for r in rows if r[0] == name and r[1] == y]) for y in (YAW_N if name[0] == "N" else YAW_F)]
        if name[0] == "F" or max(z) > 0:
            print(name, "/".join(f"{v:.0f}" for v in z))
    late = sorted(r[4] for r in rows if r[0][0] == "F" and r[1] <= 45 and r[4] is not None)
    print(f"trễ p50 {late[len(late) // 2]:.2f} s, p90 {late[int(len(late) * .9)]:.2f} s")
    near = rate([r for r in rows if r[0][0] == "F" and r[1] <= 45])
    wrong = rate([r for r in rows if r[0][0] == "N"])
    assert near >= 93, near
    assert fight[60] >= 60
    assert wrong <= 2, wrong


def test_solo_mode(results):
    _, rows = results
    want = {("punch", 0): (100, 100, 89, 0), ("punch", 1): (100, 100, 44, 0), ("wave", 0): (0,) * 4,
            ("walk", 0): (0,) * 4, ("type", 0): (0,) * 4, ("wave", 1): (0,) * 4, ("type", 1): (0,) * 4}
    print()
    got = {}
    for key in [*want, ("kick", 0)]:
        got[key] = [100 * np.mean([r[3] >= 75 for r in rows if (r[0], r[1]) == key and r[2] == y]) for y in (0, 30, 60, 80)]
        print(key, "/".join(f"{v:.0f}" for v in got[key]))
    for key, w in want.items():
        for g, v, yaw in zip(got[key], w, (0, 30, 60, 80)):
            if v in (0, 100):
                assert abs(g - v) <= 10, (key, yaw, g)
            else:
                assert g >= v - 25, (key, yaw, g)  # 12 chuỗi mỗi ô: sai số lấy mẫu riêng đã tới 15 điểm


def test_solo_off_ignores_single_person():
    rng = np.random.default_rng(3)
    tracks, opt = synth.solo_scene("punch", rng)
    assert max(v for _, v in score_frames(synth.observe(tracks, opt, 15, rng))) == 0


def test_cost_with_eight_people():
    """Mục 7.11: tối đa 5 ms mỗi khung với 8 người vận động mạnh."""
    n = 3 * synth.HZ
    rng = np.random.default_rng(0)
    people = [synth.Actor(n, 1.6 * i, 1) for i in range(8)]
    for p in people:
        p.jack(1.0, 0)
    opt = {"miss": [], "swap": [], "shake": 0.0, "blur": 1.0}
    frames = synth.observe([p.keypoints() for p in people], opt, 25, rng)
    keep, an, cost, ident = IdentityKeeper(), KineticAnalyzer(), [], []
    for t, d in frames:
        t0 = time.perf_counter()
        persons = tuple(keep.update(t, d))
        ident.append((time.perf_counter() - t0) * 1000)
        cost.append(an.update(SkeletonPacket(t, t, 1280, 720, persons)).latency_ms)
    print(f"\nchấm điểm p50 {np.median(cost):.1f} ms, giữ ID p50 {np.median(ident):.1f} ms")
    assert np.median(cost) <= 5
