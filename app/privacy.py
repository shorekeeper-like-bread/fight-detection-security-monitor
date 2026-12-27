"""Hai chế độ căn góc: làm mờ nền và che khuôn mặt. Cầm pixel gốc nhưng chỉ trả SafeFrame, không ghi đĩa."""
from __future__ import annotations

import math

import cv2
import numpy as np

from app.render import draw_overlay, fit, head_circle
from app.types import L_HIP, L_SHO, MIN_CONF, R_HIP, R_SHO, PersonPose, SafeFrame, SkeletonPacket

MAX_CELLS, MIN_CELLS, HEAD_CELLS = 48, 24, 6
HEAD_R = 0.55 / 0.25  # head_circle tính theo 0.25 L, khối che cần 0.55 L
KEEP_S, KEEP_GROW = 1.0, 1.5
HEAD_COLOR = (52, 46, 42)
GAIN, GRAIN, HALO = 2.5, 2, 8  # làm nét: độ mạnh ở mức 100%, bỏ qua hạt nhỏ, mức viền được vượt quanh điểm lân cận


def sharpen(img: np.ndarray, pct: float) -> np.ndarray:
    """Làm nét theo độ sáng, trả ảnh mới. Bỏ qua hạt nhiễu ở vùng phẳng và chặn quầng trắng quanh viền."""
    y = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    soft, near = cv2.GaussianBlur(y, (0, 0), 2), np.ones((3, 3), np.uint8)
    table = np.clip((np.arange(256) - GRAIN) * GAIN * pct / 100, 0, 255).astype(np.uint8)
    halo = np.full_like(y, HALO)
    up = cv2.min(cv2.LUT(cv2.subtract(y, soft), table), cv2.add(cv2.subtract(cv2.dilate(y, near), y), halo))
    down = cv2.min(cv2.LUT(cv2.subtract(soft, y), table), cv2.add(cv2.subtract(y, cv2.erode(y, near)), halo))
    out = cv2.add(img, cv2.merge([up] * 3))
    cv2.subtract(out, cv2.merge([down] * 3), out)
    for a in (y, soft, up, down):  # bản sao từ ảnh gốc thì xoá ngay, như bất biến B5
        a.fill(0)
    return out


class Privacy:
    """Nhớ vị trí đầu thêm 1 giây sau khi mất dấu để không lộ mặt trong lúc mô hình bỏ sót."""

    def __init__(self):
        self._heads: dict[int, tuple[float, float, float, float]] = {}

    def reset(self) -> None:
        self._heads.clear()

    def render(self, frame: np.ndarray, pkt: SkeletonPacket, mode: str, sharpen_pct: float = 0) -> SafeFrame:
        if mode not in ("align", "face"):
            raise ValueError(mode)
        h, w = frame.shape[:2]
        s = min(1.0, fit(w, h, 1280, 960))
        W, H = max(2, round(w * s)), max(2, round(h * s))
        now, late = self._track_heads(pkt)
        out = self._pixelate(frame, W, H, max([r for _, _, r in now + late], default=0) * 2 / HEAD_R)
        if mode == "face":
            mask = self._body_mask(pkt, s, W, H, now + late)
            same = (W, H) == (w, h)
            view = frame if same else cv2.resize(frame, (W, H), interpolation=cv2.INTER_AREA)
            cv2.copyTo(view, mask, out)
            x, y, bw, bh = cv2.boundingRect(mask)
            if sharpen_pct > 0 and bw:  # chỉ làm nét phần được trả lại nét, phần đã làm mờ giữ nguyên
                part = np.s_[y:y + bh, x:x + bw]
                sharp = sharpen(view[part], sharpen_pct)
                out[part] = cv2.copyTo(sharp, mask[part], out[part].copy())
                sharp.fill(0)
            if not same:
                view.fill(0)
        for x, y, r in now + late:
            cv2.circle(out, (int(x * s), int(y * s)), max(2, math.ceil(r * s)), HEAD_COLOR, -1)
        draw_overlay(out, pkt, s)
        return SafeFrame(out, mode)

    def _track_heads(self, pkt: SkeletonPacket):
        """Khối che đầu của người đang thấy, và của người vừa mất dấu (bán kính lớn gấp rưỡi)."""
        t, now = pkt.t_media, {}
        for p in pkt.persons:
            c = head_circle(p, HEAD_R)
            if c is not None:
                now[p.track_id] = c
                if not p.is_ghost:
                    self._heads[p.track_id] = (*c, t)
        self._heads = {i: v for i, v in self._heads.items() if 0 <= t - v[3] <= KEEP_S}
        late = [(x, y, r * KEEP_GROW) for i, (x, y, r, _) in self._heads.items() if i not in now]
        return list(now.values()), late

    @staticmethod
    def _pixelate(frame: np.ndarray, W: int, H: int, head_px: float) -> np.ndarray:
        """Thu xuống lưới thô để mất hẳn chi tiết, rồi phóng to và làm mờ cho dễ nhìn."""
        h, w = frame.shape[:2]
        cells = MAX_CELLS
        if head_px > 0:
            cells = int(min(MAX_CELLS, max(MIN_CELLS, HEAD_CELLS * w / head_px)))
        grid = cv2.resize(frame, (cells, max(2, round(cells * h / w))), interpolation=cv2.INTER_AREA)
        # làm mờ ở cỡ một phần tư: hình ra như nhau mà nhanh hơn nhiều so với làm ở cỡ đầy đủ
        small = cv2.resize(grid, (max(2, W // 4), max(2, H // 4)), interpolation=cv2.INTER_LINEAR)
        small = cv2.GaussianBlur(small, (0, 0), max(1.0, W / 4 / cells * 0.35))
        return cv2.resize(small, (W, H), interpolation=cv2.INTER_LINEAR)

    @staticmethod
    def _body_mask(pkt: SkeletonPacket, s: float, W: int, H: int, heads: list) -> np.ndarray:
        """Vùng được trả lại nét: thân dưới cổ của người có vai rõ, trừ chỗ hai người chồng nhau và mọi đầu."""
        mask = np.zeros((H, W), np.uint8)
        real = [p for p in pkt.persons if not p.is_ghost]
        for p in real:
            if min(p.conf[L_SHO], p.conf[R_SHO]) < MIN_CONF or any(
                    q is not p and _iou(p.box, q.box) > 0.15 for q in real):
                continue
            L = _torso(p)
            top = max(p.kpts[L_SHO, 1], p.kpts[R_SHO, 1]) + 0.08 * L
            x0, x1 = (int(min(max(v * s, 0), W)) for v in (p.box[0], p.box[2]))
            y0, y1 = (int(min(max(v * s, 0), H)) for v in (top, p.box[3]))
            mask[y0:y1, x0:x1] = 255
        # chỗ người khác đứng đè lên thì không trả lại nét: phần đó có thể là mặt của họ
        for p in pkt.persons:
            for q in real:
                if q is not p:
                    x0, x1 = (int(min(max(v * s, 0), W)) for v in (max(p.box[0], q.box[0]), min(p.box[2], q.box[2])))
                    y0, y1 = (int(min(max(v * s, 0), H)) for v in (max(p.box[1], q.box[1]), min(p.box[3], q.box[3])))
                    if x1 > x0 and y1 > y0:
                        mask[y0:y1, x0:x1] = 0
        for x, y, r in heads:
            cv2.circle(mask, (int(x * s), int(y * s)), math.ceil(r * s) + 2, 0, -1)
        return mask


def _torso(p: PersonPose) -> float:
    q = p.kpts
    if max(p.conf[L_HIP], p.conf[R_HIP]) >= MIN_CONF:
        return math.hypot(*((q[L_SHO] + q[R_SHO] - q[L_HIP] - q[R_HIP]) / 2))
    return 1.25 * math.hypot(*(q[L_SHO] - q[R_SHO]))


def _iou(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    both = w * h
    return both / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - both)
