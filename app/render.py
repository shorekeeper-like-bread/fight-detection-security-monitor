"""Vẽ khung xương, vùng cấm và chữ tiếng Việt. Chỉ nhận SkeletonPacket, không bao giờ nhận ảnh camera."""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app.types import (L_ANK, L_EAR, L_ELB, L_HIP, L_KNE, L_SHO, L_WRI, MIN_CONF, NOSE, R_ANK, R_EAR, R_ELB, R_HIP,
                       R_KNE, R_SHO, R_WRI, PersonPose, SafeFrame, SkeletonPacket)

# BGR. Không có đỏ và cam: hai màu đó chỉ dành cho cảnh báo.
PALETTE = [(255, 214, 64), (120, 230, 90), (255, 130, 110), (240, 130, 240), (90, 235, 245), (225, 225, 225),
           (200, 190, 60), (255, 170, 190)]
RED, AMBER, GRAY, WHITE = (60, 60, 255), (0, 170, 255), (150, 150, 150), (240, 240, 240)
BONES = [(L_SHO, R_SHO), (L_HIP, R_HIP), (L_SHO, L_HIP), (R_SHO, R_HIP), (L_SHO, L_ELB), (L_ELB, L_WRI),
         (R_SHO, R_ELB), (R_ELB, R_WRI), (L_HIP, L_KNE), (L_KNE, L_ANK), (R_HIP, R_KNE), (R_KNE, R_ANK)]
DOTS = [L_ELB, R_ELB, L_WRI, R_WRI, L_KNE, R_KNE, L_ANK, R_ANK]
DRAW_CONF = 0.25
FONT_FILES = [Path("C:/Windows/Fonts/segoeui.ttf"), Path("C:/Windows/Fonts/arial.ttf")]
EVENT_NAMES = {"fight": "ẨU ĐẢ", "zone": "XÂM NHẬP VÙNG CẤM"}


@lru_cache(maxsize=16)
def _font(size: int):
    for f in FONT_FILES:
        if f.exists():
            return ImageFont.truetype(str(f), size)
    return ImageFont.load_default(size)


@lru_cache(maxsize=512)
def _sprite(text: str, size: int) -> np.ndarray:
    """Mặt nạ chữ 0-1. cv2.putText in tiếng Việt thành dấu hỏi nên phải vẽ bằng Pillow."""
    font = _font(size)
    x0, y0, x1, y1 = font.getbbox(text)
    im = Image.new("L", (max(1, x1 - x0 + 2), max(1, y1 - y0 + 2)))
    ImageDraw.Draw(im).text((1 - x0, 1 - y0), text, font=font, fill=255)
    return (np.asarray(im, np.float32) / 255)[..., None]


def put_text(img: np.ndarray, text: str, x: float, y: float, size: int, color=WHITE, back=None) -> None:
    """Vẽ chữ với góc trên trái (x, y), tự đẩy vào trong khung; back là màu nền đặc."""
    mask = _sprite(text, size)
    h, w = mask.shape[:2]
    H, W = img.shape[:2]
    pad = 6 if back is not None else 0
    if w + 2 * pad >= W or h + 2 * pad >= H:
        return
    x = int(min(max(x, pad), W - w - pad))
    y = int(min(max(y, pad), H - h - pad))
    if back is not None:
        cv2.rectangle(img, (x - pad, y - pad), (x + w + pad - 1, y + h + pad - 1), back, -1)
    area = img[y:y + h, x:x + w]
    area[:] = (area * (1 - mask) + np.array(color, np.float32) * mask).astype(np.uint8)


def head_circle(p: PersonPose, k: float = 1.0) -> tuple[float, float, float] | None:
    """Tâm và bán kính đầu (bán kính = k x 0.25 L); thiếu khớp mặt thì suy từ vai và hông."""
    q, c = p.kpts, p.conf
    sh, hip = (q[L_SHO] + q[R_SHO]) / 2, (q[L_HIP] + q[R_HIP]) / 2
    if max(c[L_HIP], c[R_HIP]) >= MIN_CONF:
        L = math.hypot(*(sh - hip))
    else:
        L = 1.25 * math.hypot(*(q[L_SHO] - q[R_SHO]))
        hip = sh + np.array([0, L], np.float32)
    L = max(L, 0.6 * math.hypot(*(q[L_SHO] - q[R_SHO])))
    face = [i for i in range(NOSE, R_EAR + 1) if c[i] >= MIN_CONF]
    if face:
        x, y = q[face].mean(0)
    elif max(c[L_SHO], c[R_SHO]) >= MIN_CONF:
        x, y = sh + (sh - hip) * 0.42
    else:
        return None
    return float(x), float(y), max(k * 0.25 * L, 2.0)


def _dim(color, f: float):
    return tuple(int(v * f) for v in color)


def draw_overlay(img: np.ndarray, pkt: SkeletonPacket, scale: float, ox: float = 0, oy: float = 0) -> None:
    """Vẽ vùng cấm, khung xương và đường nối cảnh báo lên img (toạ độ gốc nhân scale rồi cộng lề)."""
    unit = max(1.0, img.shape[0] / 720)
    text = int(round(19 * unit))

    def at(x, y):
        return int(round(min(max(x * scale + ox, -9999), 9999))), int(round(min(max(y * scale + oy, -9999), 9999)))

    for z in pkt.zone_states:
        pts = np.array([at(x * pkt.width, y * pkt.height) for x, y in z.points], np.int32)
        color = {"alarm": RED, "occupied": AMBER}.get(z.state, GRAY)
        if z.state == "alarm":
            x0, y0 = np.maximum(pts.min(0), 0)
            x1, y1 = np.minimum(pts.max(0) + 1, [img.shape[1], img.shape[0]])
            if x1 > x0 and y1 > y0:
                roi = img[y0:y1, x0:x1]
                fill = roi.copy()
                cv2.fillPoly(fill, [pts - [x0, y0]], RED)
                cv2.addWeighted(fill, 0.35, roi, 0.65, 0, roi)
        cv2.polylines(img, [pts], True, color, int(2 * unit), cv2.LINE_AA)

    red = {i for a, b, _ in pkt.pairs for i in (a, b)} if pkt.state == "alarm" else set()
    centers = {}
    for p in pkt.persons:
        color = RED if p.track_id in red else PALETTE[p.track_id % len(PALETTE)]
        if p.is_ghost:
            color = _dim(color, 0.4)
        q, c = p.kpts, p.conf
        size = math.hypot(p.box[2] - p.box[0], p.box[3] - p.box[1]) * scale
        thick = int(min(max(size / 110, 1.5), 6))
        for a, b in BONES:
            if c[a] >= DRAW_CONF and c[b] >= DRAW_CONF:
                cv2.line(img, at(*q[a]), at(*q[b]), color, thick, cv2.LINE_AA)
        for k in DOTS:
            if c[k] >= DRAW_CONF:
                cv2.circle(img, at(*q[k]), thick + 1, color, -1, cv2.LINE_AA)
        head = head_circle(p)
        if head:
            x, y, r = head
            cv2.circle(img, at(x, y), max(3, int(r * scale)), color, thick, cv2.LINE_AA)
            sh = (q[L_SHO] + q[R_SHO]) / 2
            put_text(img, f"#{p.track_id}", *at(x + r * 1.2, y - r * 1.4), int(text * 0.8), color)
            centers[p.track_id] = at(*((sh + (q[L_HIP] + q[R_HIP]) / 2) / 2)) if max(c[L_HIP], c[R_HIP]) >= MIN_CONF \
                else at(*sh)

    for z in pkt.zone_states:
        color = {"alarm": RED, "occupied": AMBER}.get(z.state, GRAY)
        x, y = at(min(p[0] for p in z.points) * pkt.width, min(p[1] for p in z.points) * pkt.height)
        if z.state == "alarm":
            put_text(img, f"XÂM NHẬP VÙNG CẤM: {z.name}", x + 6, y + 6, text, WHITE, RED)
        else:
            put_text(img, z.name + (f"  {z.dwell:.1f} giây" if z.state == "occupied" else ""), x + 6, y + 6, text, color)
    if pkt.state == "alarm":
        for a, b, s in pkt.pairs:
            if a in centers and b in centers:
                pa, pb = centers[a], centers[b]
                cv2.line(img, pa, pb, RED, int(3 * unit), cv2.LINE_AA)
                put_text(img, f"ẨU ĐẢ {s:.0f}%", (pa[0] + pb[0]) / 2 - 40, (pa[1] + pb[1]) / 2 - 34 * unit, text,
                         WHITE, RED)


def fit(width: int, height: int, max_w: int, max_h: int) -> float:
    return min(max_w / max(width, 1), max_h / max(height, 1))


def skeleton_frame(pkt: SkeletonPacket, max_w: int = 1280, max_h: int = 960) -> SafeFrame:
    """Chế độ Ẩn danh tuyệt đối: nền đen, chỉ có khung xương."""
    s = min(1.0, fit(pkt.width, pkt.height, max_w, max_h))
    img = np.zeros((max(2, round(pkt.height * s)), max(2, round(pkt.width * s)), 3), np.uint8)
    draw_overlay(img, pkt, s)
    return SafeFrame(img, "black")


def blank_frame(width: int = 1280, height: int = 720, mode: str = "black") -> SafeFrame:
    return SafeFrame(np.zeros((height, width, 3), np.uint8), mode)


def clip_frame(pkt: SkeletonPacket, title: str, clock: str) -> np.ndarray:
    """Một khung của clip bằng chứng: 1280x720, nền đen, giữ tỉ lệ."""
    img = np.zeros((720, 1280, 3), np.uint8)
    s = fit(pkt.width, pkt.height, 1280, 720)
    draw_overlay(img, pkt, s, (1280 - pkt.width * s) / 2, (720 - pkt.height * s) / 2)
    put_text(img, title, 14, 12, 22, WHITE, RED if pkt.state == "alarm" or any(
        z.state == "alarm" for z in pkt.zone_states) else (70, 70, 70))
    put_text(img, clock, 1270, 12, 20, WHITE, (40, 40, 40))
    put_text(img, f"Điểm bạo lực {pkt.score:.0f}%", 14, 700, 20, WHITE, (40, 40, 40))
    return img
