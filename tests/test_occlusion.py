"""Khung xương nhảy chỗ khi bị che hoặc khi mô hình bắt sang người khác không được tính là đòn đánh.

Cả hai cảnh rút ra từ video thật quay chỗ đông người, nơi bản trước báo nhầm ẩu đả.
"""
import numpy as np
import pytest

from app.analyzers.kinetic import KineticAnalyzer
from app.types import L_ELB, L_WRI, R_ELB, R_WRI, PersonPose, SkeletonPacket
from tests import synth

ARMS = [L_ELB, R_ELB, L_WRI, R_WRI]


def person(pid, x, L=120.0, reach=0.0, ghost=False):
    a = synth.Actor(1, 0, 1)
    q = a.keypoints()[0] * L + [x, 400.0]
    q[[L_ELB, R_ELB]] = q[[5, 6]] + [0.25 * L * (1 + reach), 0.25 * L]
    q[[L_WRI, R_WRI]] = q[[L_ELB, R_ELB]] + [0.45 * L * reach, 0.35 * L * (1 - reach)]
    return PersonPose(pid, q.astype(np.float32), np.full(17, 0.9, np.float32), (0, 0, 10, 10), is_ghost=ghost)


def peak(people_at, fps, seconds=6.0):
    an = KineticAnalyzer()
    return max(an.update(SkeletonPacket(n / fps, n / fps, 1280, 720, people_at(n / fps))).score
               for n in range(int(seconds * fps)))


@pytest.mark.parametrize("fps", [15, 30])
def test_back_from_behind_someone(fps):
    """Người 1 đặt tay lên người 2, cứ 0.7 giây bị che 0.3 giây; lúc hiện lại, tay bị đọc sai chỗ 0.06 giây rồi mới về đúng."""
    def people(t):
        phase = t % 0.7
        hidden = t > 1.5 and phase < 0.3
        wrong = t > 1.5 and 0.3 <= phase < 0.36
        return person(1, 400, reach=0.0 if wrong else 1.0, ghost=hidden), person(2, 520)
    assert peak(people, fps) < 75


@pytest.mark.parametrize("fps", [15, 30])
def test_skeleton_jumps_to_bigger_person(fps):
    """Khung xương của người 2 nhảy qua nhảy lại sang một người to gấp rưỡi đứng gần camera."""
    def people(t):
        near = t > 1.5 and t % 1.0 < 0.5
        return person(1, 480, L=190), person(2, 300, L=190 if near else 118, reach=1.0 if near else 0.0)
    assert peak(people, fps) < 75


def test_slow_machine_still_scores():
    """Máy chậm cho khung hình cách nhau 0.2 giây: không được coi mọi người là vừa bị che."""
    a = KineticAnalyzer()
    for n in range(10):
        a.update(SkeletonPacket(n * 0.2, n * 0.2, 1280, 720, (person(1, 400), person(2, 520))))
    assert all(b.muted < 0.5 for b in a.bodies.values())
