"""Đo trên video thật: evaluate.py <thư mục fight> <thư mục normal> [--threshold 75]

Mỗi video ẩu đả phải có ít nhất một lần báo động, mỗi video thường phải không có lần nào.
Chỉ in số ra màn hình, không ghi hình hay khung xương xuống ổ đĩa.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app  # noqa: F401  (đặt chế độ offline cho Ultralytics trước khi nạp)
import cv2  # noqa: E402
import numpy as np  # noqa: E402

from app.analyzers.fightnet import load_learned  # noqa: E402
from app.analyzers.registry import AlarmGate, AnalyzerHub  # noqa: E402
from app.config import SettingsStore  # noqa: E402
from app.identity import IdentityKeeper  # noqa: E402
from app.types import VIDEO_TYPES, SkeletonPacket  # noqa: E402

MAX_FPS = 30.0


def run(path: Path, pose, violence, threshold: float, learned) -> dict:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError("không mở được")
    native = cap.get(cv2.CAP_PROP_FPS) or MAX_FPS
    keeper, hub, gate = IdentityKeeper(), AnalyzerHub(learned=learned), AlarmGate()
    hub.reset()
    hub.kinetic.configure(violence.speed_sensitivity_pct, violence.proximity_pct)
    alarms, peak, people, last, n, state = [], 0.0, 0, -1.0, 0, "normal"
    while True:
        ok, bgr = cap.read()
        if not ok:
            break
        t = n / native
        n += 1
        if last >= 0 and t - last < 1 / MAX_FPS - 1e-3:  # video 60 khung/giây thì bỏ bớt như khi chạy thật
            bgr[:] = 0
            continue
        h, w = bgr.shape[:2]
        if last < 0:
            pose.warmup(w, h)
            pose.reset()
        last = t
        dets = pose.track(bgr)
        bgr[:] = 0
        persons = tuple(keeper.update(t, dets))
        out = hub.update(SkeletonPacket(t, 0.0, w, h, persons))
        before, (state, _) = state, gate.update(t, out, threshold)
        if state == "alarm" and before != "alarm":
            alarms.append(t)
        peak, people = max(peak, out.score), max(people, len(persons))
    cap.release()
    if n == 0:
        raise ValueError("không đọc được khung nào")
    return {"seconds": n / native, "peak": peak, "alarms": alarms, "people": people}


def main() -> int:
    ap = argparse.ArgumentParser(description="Đo tỉ lệ bắt đúng và báo nhầm trên video thật")
    ap.add_argument("fight", type=Path, help="thư mục video có ẩu đả")
    ap.add_argument("normal", type=Path, help="thư mục video sinh hoạt thường")
    ap.add_argument("--threshold", type=float, help="ngưỡng báo động, mặc định lấy trong cài đặt")
    ap.add_argument("--formula", action="store_true", help="chỉ dùng công thức, không dùng mô hình học từ video")
    args = ap.parse_args()
    groups = []
    for folder in (args.fight, args.normal):
        files = sorted(p for p in folder.glob("**/*") if p.suffix.lower() in VIDEO_TYPES) if folder.is_dir() else []
        if not files:
            print(f"Không có video nào trong {folder}")
            return 2
        groups.append(files)

    from app.pose import PoseEstimator
    cfg = SettingsStore().current
    threshold = args.threshold or cfg.violence.threshold_pct
    pose = PoseEstimator(cfg.model)
    learned = None if args.formula else load_learned()
    print(f"Mô hình {pose.name} trên {pose.device_name}, ngưỡng {threshold:.0f}%\n")
    print(f"{'Loại':<8}{'Kết quả':<11}{'Cao nhất':>9}{'Báo lần':>9}{'Lần đầu':>9}{'Dài':>8}{'Người':>7}  Video")
    rows, broken = ([], []), 0
    for kind, files in enumerate(groups):
        for path in files:
            try:
                r = run(path, pose, cfg.violence, threshold, learned)
            except (ValueError, cv2.error) as e:
                broken += 1
                print(f"{'HỎNG':<8}{path.name}: {e}")
                continue
            rows[kind].append(r)
            hit = bool(r["alarms"])
            verdict = ("BẮT ĐÚNG" if hit else "BỎ SÓT") if kind == 0 else ("BÁO NHẦM" if hit else "ĐÚNG")
            first = f"{r['alarms'][0]:.1f}s" if hit else "-"
            print(f"{('ẩu đả', 'thường')[kind]:<8}{verdict:<11}{r['peak']:>8.0f}%{len(r['alarms']):>9}{first:>9}"
                  f"{r['seconds']:>7.1f}s{r['people']:>7}  {path.name}", flush=True)

    fight, normal = rows
    print()
    if fight:
        hits = [r["alarms"][0] for r in fight if r["alarms"]]
        print(f"Bắt đúng: {len(hits)}/{len(fight)} video ({100 * len(hits) / len(fight):.0f}%)")
        if hits:
            print(f"Lần báo đầu: giây thứ {np.median(hits):.1f} (trung vị, tính từ đầu video). "
                  "Muốn ra độ trễ thật thì trừ đi giây bắt đầu xô xát.")
    if normal:
        wrong = sum(bool(r["alarms"]) for r in normal)
        hours = sum(r["seconds"] for r in normal) / 3600
        count = sum(len(r["alarms"]) for r in normal)
        print(f"Báo nhầm: {wrong}/{len(normal)} video ({100 * wrong / len(normal):.0f}%), {count} lần trong {hours * 60:.1f} phút")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
