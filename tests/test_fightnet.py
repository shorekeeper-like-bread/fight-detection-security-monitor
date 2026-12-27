"""Mô hình học từ khung xương: chia dữ liệu không lẫn cảnh, học được, lưu và nạp lại cho cùng kết quả."""
import json
from types import SimpleNamespace

import numpy as np
import pytest
import torch

from app.analyzers.fightnet import FightNetAnalyzer, load_learned
from app.analyzers.registry import AnalyzerHub
from app.identity import IdentityKeeper
from app.types import AnalyzerOutput
from tests import synth
from tools import train_fight as tf


def save_scene(folder, name, label, seed, group):
    rng = np.random.default_rng([seed, label])
    tracks, opt = synth.make_scene(name, rng, seconds=5.0)
    keeper, rows, times = IdentityKeeper(), [], []
    for t, dets in synth.observe(synth.project(tracks, int(rng.integers(0, 40)), 0), opt, 15, rng):
        for p in keeper.update(t, dets):
            rows.append(np.concatenate([[len(times), p.track_id, p.is_ghost], p.box, p.kpts.ravel(), p.conf]))
        times.append(t)
    file = f"{label}-{seed}.npz"
    np.savez_compressed(folder / file, t=np.array(times), size=np.array([1280, 720]), rows=np.array(rows, np.float32))
    return {"file": file, "label": label, "group": group}


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(tf, "STORE", tmp_path)
    monkeypatch.setattr(tf, "ROOT", tmp_path)
    (tmp_path / "gia").mkdir()
    index = [save_scene(tmp_path / "gia", names[k % len(names)], y, k, f"gia/{y}-{k // 2}")
             for y, names in ((1, ("F01", "F02", "F03")), (0, ("N01", "N03", "N05"))) for k in range(30)]
    (tmp_path / "gia" / "index.json").write_text(json.dumps(index), encoding="utf-8")
    return tmp_path


def test_train_learns_and_never_mixes_scenes(store, capsys):
    clips = tf.load(["gia"])
    fold = tf.fold_of(clips)
    where = {}
    for c, f in zip(clips, fold):
        assert where.setdefault(c["group"], f) == f
    assert min(np.bincount(fold, minlength=tf.FOLDS)) >= 8

    args = SimpleNamespace(sets=["gia"], epochs=150, nets=1, drawn=0, quick=True)
    assert tf.train(args) == 0
    assert "Ứng dụng chưa dùng" in capsys.readouterr().out
    data = torch.load(store / "fightnet.pt", weights_only=True)
    fast = tf.peaks(data["nets"], clips)
    label = np.array([c["label"] for c in clips])
    assert np.median(fast[label == 1]) > np.median(fast[label == 0]) + 25

    an = FightNetAnalyzer(store / "fightnet.pt")  # chạy thật từng khung phải ra đúng số đo lúc huấn luyện
    for i in (0, 31):
        with np.load(store / "gia" / clips[i]["file"]) as z:
            pk = tf.packets(dict(z))
        an.reset()
        assert max(an.update(p).score for p in pk) == pytest.approx(fast[i], abs=0.05)

    tf.train(SimpleNamespace(**{**vars(args), "epochs": 2}))
    assert len(list(store.glob("fightnet-*.pt"))) == 1  # bản cũ được giữ lại


class Fixed(FightNetAnalyzer):
    """Mô hình giả luôn trả một mức."""

    def __init__(self, level):
        self.level = level

    def reset(self):
        pass

    def update(self, packet):
        return AnalyzerOutput(self.level, ((2, 1, self.level),))


@pytest.mark.parametrize("ai, solo, on, want", [
    (10, False, True, 45), (60, False, True, 90), (80, False, True, 90), (95, False, True, 95),
    (10, True, True, 90), (10, False, False, 90)])
def test_ai_can_raise_or_hold_back_the_formula(ai, solo, on, want):
    hub = AnalyzerHub(learned=Fixed(ai))
    hub.kinetic.solo, hub.use_learned = solo, on
    hub.kinetic.update = lambda p: AnalyzerOutput(90.0, ((1, 2, 90.0),))
    out = hub.update(tf.SkeletonPacket(1.0, 0, 640, 360))
    assert out.score == want and out.pairs == ((1, 2, want),)


def test_ai_doubt_is_remembered_two_seconds():
    ai = Fixed(70)
    hub = AnalyzerHub(learned=ai)
    hub.kinetic.update = lambda p: AnalyzerOutput(90.0)
    at = lambda t: hub.update(tf.SkeletonPacket(t, 0, 640, 360)).score
    assert at(0.0) == 90
    ai.level = 0
    assert at(1.9) == 90 and at(2.1) == 45


def test_missing_or_broken_model_falls_back(tmp_path):
    assert load_learned(tmp_path / "khong_co.pt") is None
    (tmp_path / "hong.pt").write_bytes(b"hong")
    assert load_learned(tmp_path / "hong.pt") is None


def test_same_background_is_one_scene():
    rng = np.random.default_rng(1)
    a, b = rng.normal(size=576), rng.normal(size=576)
    norm = lambda x: (x - x.mean()) / np.linalg.norm(x - x.mean())
    g = tf.scene_groups([norm(a), norm(b), norm(a + 0.2 * rng.normal(size=576))])
    assert g[0] == g[2] != g[1]


def test_empty_video_is_not_a_fight():
    an = FightNetAnalyzer({"nets": [tf.FightNet().state_dict()]})
    assert max(an.update(tf.SkeletonPacket(i / 15, 0, 640, 360)).score for i in range(45)) == 0
