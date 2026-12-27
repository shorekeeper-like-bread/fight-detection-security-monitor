import numpy as np
import pytest

from app.identity import IdentityKeeper, drop_duplicates
from app.types import PersonPose, SkeletonPacket
from tests import synth


def body(x, units=True):
    a = synth.Actor(2, x, 1)
    return a.keypoints()[0]


def det(raw, x, conf=0.9):
    return synth.detection(raw, body(x), np.full(17, conf))


def ids(people, ghosts=False):
    return {p.track_id: p for p in people if ghosts or not p.is_ghost}


def test_swap_is_undone():
    k = IdentityKeeper()
    for i in range(10):
        out = k.update(i / 15, [det(1, 0), det(2, 1.5)])
    left = min(out, key=lambda p: p.box[0]).track_id
    for i in range(10, 20):
        out = k.update(i / 15, [det(2, 0), det(1, 1.5)])
        assert min(out, key=lambda p: p.box[0]).track_id == left


def test_new_raw_id_inherits_logical_id():
    k = IdentityKeeper()
    first = k.update(0, [det(1, 0)])[0].track_id
    k.update(0.1, [])
    assert k.update(1.0, [det(9, 0.3)])[0].track_id == first
    k.update(1.1, [])
    assert k.update(4.5, [det(12, 0.3)])[0].track_id != first


def test_ghost_follows_partner_then_expires():
    k = IdentityKeeper()
    for i in range(5):
        k.update(i / 10, [det(1, 0), det(2, 1.2)])
    out = k.update(0.6, [det(1, 0.5)])
    ghost = [p for p in out if p.is_ghost]
    assert len(ghost) == 1
    x0 = body(1.2)[11, 0] * synth.PX + 500
    assert ghost[0].kpts[11, 0] == pytest.approx(x0 + 0.5 * synth.PX, abs=0.15 * synth.PX)
    assert not [p for p in k.update(2.7, [det(1, 0.5)]) if p.is_ghost]


def test_far_person_leaves_no_ghost():
    k = IdentityKeeper()
    for i in range(5):
        k.update(i / 10, [det(1, 0), det(2, 4)])
    assert len(k.update(0.6, [det(1, 0)])) == 1


def test_duplicate_skeleton_removed():
    kept = drop_duplicates([det(1, 0, 0.6), det(2, 0.05, 0.9), det(3, 1.5)])
    assert sorted(d.raw_id for d in kept) == [2, 3]


def test_images_cannot_enter_packets():
    img = np.zeros((720, 1280, 3), np.uint8)
    with pytest.raises(TypeError):
        PersonPose(1, img, np.zeros(17, np.float32), (0, 0, 1, 1))
    with pytest.raises(TypeError):
        SkeletonPacket(0, 0, 10, 10, (img,))
    with pytest.raises((TypeError, ValueError)):
        SkeletonPacket(0, 0, 10, 10, pairs=(img,))
    with pytest.raises(TypeError):
        SkeletonPacket(0, 0, 10, 10, state=img)
