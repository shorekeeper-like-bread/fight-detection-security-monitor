"""A1, A3, A15: ảnh gốc không lọt ra clip, không lọt qua tường pixel, luôn bị xoá sau khi dùng."""
import ast
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

from app.capture import make_source
from app.config import SettingsStore
from app.events import EventLog
from app.pipeline import Pipeline
from app.privacy import Privacy, sharpen
from app.render import clip_frame, skeleton_frame
from app.types import PersonPose, SafeFrame, SkeletonPacket
from app.zones import ZoneManager
from tests import synth
from tests.helpers import FakeCamera, FakePose, ListSink, wait_for

APP = Path(__file__).parent.parent / "app"
PIXEL_SIDE = {"capture", "pose", "privacy", "pipeline"}


def local_imports(path: Path) -> set[str]:
    out = set()
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("app"):
            out |= {node.module} | {f"{node.module}.{a.name}" for a in node.names}
        elif isinstance(node, ast.Import):
            out |= {a.name for a in node.names if a.name.startswith("app")}
    return {m.removeprefix("app.") for m in out}


def test_modules_behind_the_wall_never_import_pixel_modules():
    for path in APP.rglob("*.py"):
        if path.stem in PIXEL_SIDE | {"main", "server"}:
            continue
        assert not local_imports(path) & PIXEL_SIDE, path.name
    # server chỉ được lấy kiểu mô tả nguồn và hàm quét USB, main chỉ lấy hàm nạp mô hình
    text = (APP / "server.py").read_text("utf-8")
    assert "app.pose" not in text and "app.privacy" not in text
    for path in APP.rglob("*.py"):
        code = path.read_text("utf-8")
        for bad in ("imwrite", "VideoWriter(", ".plot(", "save_crop", "save=True"):
            assert bad not in code, (path.name, bad)


def test_only_render_and_privacy_make_safe_frames():
    with pytest.raises(PermissionError):
        SafeFrame(np.zeros((2, 2, 3), np.uint8), "black")


def person(pid, x, y, scale=1.0, conf=0.9, w=1280):
    q = synth.Actor(2, 0, 1).keypoints()[0] * synth.PX * scale + (x, y)
    q = q.astype(np.float32)
    box = (*q.min(0) - 20 * scale, *q.max(0) + 10 * scale)
    return PersonPose(pid, q, np.full(17, conf, np.float32), box)


def blocky_error(img, ref):
    """Còn bao nhiêu chi tiết tần số cao của ref nằm trong img (0 là mất hẳn)."""
    a = img.astype(float) - cv2.GaussianBlur(img, (0, 0), 6)
    b = ref.astype(float) - cv2.GaussianBlur(ref, (0, 0), 6)
    return float((a * b).sum() / max((b * b).sum(), 1))


@pytest.mark.parametrize("pct", [0, 100])
@pytest.mark.parametrize("scale", [0.4, 1.0, 2.5])
def test_faces_are_destroyed_in_both_align_modes(scale, pct):
    rng = np.random.default_rng(0)
    img = rng.integers(0, 256, (720, 1280, 3), np.uint8)
    p = person(1, 640, 420, scale)
    pkt = SkeletonPacket(1, 1, 1280, 720, (p,))
    for mode in ("align", "face"):
        out = Privacy().render(img, pkt, mode, pct).bgr
        r = int(0.55 * synth.PX * scale)
        x, y = p.kpts[:5].mean(0).astype(int)
        y0, y1, x0, x1 = max(0, y - r), y + r, max(0, x - r), x + r
        assert abs(blocky_error(out[y0:y1, x0:x1], img[y0:y1, x0:x1])) < 0.03
        body = np.s_[int(p.kpts[11, 1]) - 20:int(p.kpts[11, 1]) + 20, int(p.kpts[11, 0]) + 25:int(p.box[2]) - 2]
        if scale == 1.0:
            kept = blocky_error(out[body], img[body])
            assert kept < 0.05 if mode == "align" else kept > 0.9


def test_sharpen_restores_edges_without_halo_or_grain():
    img = np.full((80, 120, 3), 60, np.uint8)
    img[:, 60:] = 180
    soft = cv2.GaussianBlur(img, (0, 0), 1.5)
    gap = [np.abs(a.astype(int) - img).sum() for a in (soft, sharpen(soft, 50), sharpen(soft, 100))]
    assert gap[1] < gap[0] * 0.85 and gap[2] < gap[0] * 0.85  # gần với viền thật hơn bản mờ
    out = sharpen(soft, 100)
    assert out.min() >= 60 - 8 and out.max() <= 180 + 8  # viền không bị quầng
    grain = np.clip(120 + np.random.default_rng(0).normal(0, 1, img.shape), 0, 255).astype(np.uint8)
    assert sharpen(grain, 100).std() < grain.std() * 1.3  # vùng phẳng không nổi hạt


@pytest.mark.parametrize("size", [(1280, 720), (1920, 1080)])
def test_sharpen_touches_only_the_part_already_shown_clear(size):
    """Bật làm nét không được đổi một điểm ảnh nào ở phần đã làm mờ và khối che đầu."""
    w, h = size
    rng = np.random.default_rng(3)
    img = cv2.GaussianBlur(rng.integers(0, 256, (h, w, 3), np.uint8), (0, 0), 1)
    keep = img.copy()
    pkt = SkeletonPacket(1, 1, w, h, (person(1, w // 2, h * 0.58),))
    a = Privacy().render(img, pkt, "face", 0).bgr
    b = Privacy().render(img, pkt, "face", 100).bgr
    H, W = a.shape[:2]
    mask = Privacy._body_mask(pkt, W / w, W, H, Privacy()._track_heads(pkt)[0])
    changed = (a != b).any(2)
    assert changed[mask > 0].mean() > 0.2 and not changed[mask == 0].any()
    assert (img == keep).all()
    assert (Privacy().render(img, pkt, "align", 0).bgr == Privacy().render(img, pkt, "align", 100).bgr).all()


def test_missed_person_stays_blurred_and_lost_head_stays_covered():
    img = np.random.default_rng(0).integers(0, 256, (720, 1280, 3), np.uint8)
    pr = Privacy()
    out = pr.render(img, SkeletonPacket(0, 0, 1280, 720), "face").bgr
    assert abs(blocky_error(out, img)) < 0.03
    p, other = person(1, 300, 400), person(2, 330, 400)
    pr.render(img, SkeletonPacket(1, 1, 1280, 720, (p,)), "face")
    x, y = p.kpts[:5].mean(0).astype(int)
    out = pr.render(img, SkeletonPacket(1.8, 1, 1280, 720), "face").bgr
    assert np.ptp(out[y - 20:y + 20, x - 20:x + 20], axis=(0, 1)).max() == 0
    out = pr.render(img, SkeletonPacket(2.5, 1, 1280, 720), "face").bgr
    assert np.ptp(out[y - 20:y + 20, x - 20:x + 20], axis=(0, 1)).max() > 0
    # hai người chồng nhau: không ai được trả lại nét
    out = pr.render(img, SkeletonPacket(3, 1, 1280, 720, (p, other)), "face").bgr
    area = np.s_[380:420, 350:390]
    assert abs(blocky_error(out[area], img[area])) < 0.05


def rig(tmp_path, pose):
    sink = ListSink()
    p = Pipeline(SettingsStore(tmp_path / "s.json"), EventLog(tmp_path / "alerts"), ZoneManager(tmp_path / "z.json"),
                 sink, lambda: pose)
    p.start()
    return p, sink


def outside_ink(decoded, drawn) -> int:
    """Giá trị lớn nhất nằm ngoài nét vẽ (nới 6 px). Nét vẽ lấy từ khung trước khi nén."""
    near = cv2.dilate((drawn.max(2) > 0).astype(np.uint8), np.ones((13, 13), np.uint8)) > 0
    return int(decoded[~near].max())


def test_clip_has_no_camera_pixels_in_any_mode(tmp_path, monkeypatch):
    """A1: nguồn là nhiễu màu, chạy cả ba chế độ trong lúc báo động, rồi giải mã clip."""
    drawn = []

    def spy(*args):
        drawn.append(clip_frame(*args))
        return drawn[-1]
    monkeypatch.setattr("app.recorder.clip_frame", spy)
    cam, pose = FakeCamera(size=(1280, 720), noise=True), FakePose()
    p, sink = rig(tmp_path, pose)
    p.store.patch({"clip": {"pre_s": 2, "post_s": 1, "max_s": 10}})
    p.open_source(make_source("url", cam.url))
    seen = set()
    for mode in ("black", "align", "face"):
        wait_for(lambda: p.snapshot()["source"]["status"] == "live")
        p.set_mode(mode)
        time.sleep(3)
        seen |= {m for m, _ in sink.frames}
    assert seen == {"black", "align", "face"}
    p.close()
    cam.close()
    assert max(pose.seen) > 200  # mô hình đúng là đã nhận ảnh nhiễu
    clips = sorted((tmp_path / "alerts").glob("*.mp4"), key=lambda c: c.stat().st_mtime)
    assert clips
    checked, worst = 0, 0
    for c in clips:
        cap = cv2.VideoCapture(str(c))
        while True:
            ok, im = cap.read()
            if not ok:
                break
            worst = max(worst, outside_ink(im, drawn[checked]))
            assert (drawn[checked].max(2) > 0).mean() < 0.12  # nhiễu màu phủ kín khung thì tỉ lệ này gần 1
            checked += 1
        cap.release()
    print(f"\nđã soi {checked} khung trong {len(clips)} clip, ngoài nét vẽ sáng nhất {worst}/255")
    assert checked == len(drawn) > 100
    assert worst <= 24
    # đối chứng: chỉ cần lẫn 15% ảnh camera là phép đo này phải bắt được
    noise = np.random.default_rng(0).integers(0, 256, im.shape if im is not None else (720, 1280, 3), np.uint8)
    assert outside_ink(cv2.addWeighted(drawn[0], 0.85, noise, 0.15, 0), drawn[0]) > 24


def test_raw_buffers_are_wiped_and_failure_shows_black(tmp_path, monkeypatch):
    """A15: B5 (xoá khung gốc), B7 (ẩn danh hỏng thì khung đen), B6 (đổi nguồn về nền đen, tắt Solo)."""
    from app.capture import CameraGrabberThread
    kept, real = [], CameraGrabberThread.release

    def spy(self, f):
        real(self, f)
        kept.append(bool(f.bgr.any()))
    monkeypatch.setattr(CameraGrabberThread, "release", spy)
    cam = FakeCamera(noise=True)
    p, sink = rig(tmp_path, FakePose())
    assert p.mode == "black" and not p.solo
    p.open_source(make_source("url", cam.url))
    wait_for(lambda: len(kept) > 20)
    p.set_mode("align")
    p.set_solo(True)
    wait_for(lambda: sink.frames and sink.frames[-1][0] == "align")
    assert sink.frames[-1][1].max() > 0 and p.solo
    monkeypatch.setattr(p.privacy, "render", lambda *a: 1 / 0)
    time.sleep(0.4)
    assert p.mode == "align" and sink.frames[-1][0] == "black" and sink.frames[-1][1].max() == 0
    p.open_source(make_source("url", cam.url))
    wait_for(lambda: p.mode == "black" and not p.solo)
    p.close()
    cam.close()
    assert not any(kept)


def test_align_mode_times_out(tmp_path):
    cam = FakeCamera()
    p, sink = rig(tmp_path, FakePose(fight=False))
    p.store.patch({"ui": {"align_timeout_s": 10}})
    p.open_source(make_source("url", cam.url))
    wait_for(lambda: len(sink.frames) > 5)
    p.set_mode("face")
    wait_for(lambda: p.mode == "face")
    assert 8 <= p.snapshot()["mode_seconds_left"] <= 10
    p._mode_end = time.monotonic() + 0.2
    wait_for(lambda: p.mode == "black" and sink.frames[-1][0] == "black", 2)
    p.close()
    cam.close()


def test_thirty_errors_stop_the_source(tmp_path):
    cam, pose = FakeCamera(fps=60), FakePose()
    p, sink = rig(tmp_path, pose)
    p.open_source(make_source("url", cam.url))
    wait_for(lambda: len(sink.frames) > 5)
    pose.fail = True
    wait_for(lambda: p.snapshot()["source"]["status"] == "error", 8)
    p.close()
    cam.close()


def test_black_frame_is_built_only_from_numbers():
    pkt = SkeletonPacket(0, 0, 1280, 720, (person(1, 600, 400),))
    f = skeleton_frame(pkt)
    assert f.mode == "black" and (f.bgr.max(2) == 0).mean() > 0.95
    assert (clip_frame(pkt, "ẨU ĐẢ", "x").max(2) == 0).mean() > 0.9
