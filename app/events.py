"""Nhật ký sự kiện (alerts/events.jsonl), ghim, xoá và dọn clip quá hạn."""
from __future__ import annotations

import json
import logging
import math
import re
import secrets
import threading
import time
from dataclasses import asdict, fields, replace
from pathlib import Path
from typing import Callable

from app.config import ALERTS_DIR, Clip, write_atomic
from app.types import AlertEvent

log = logging.getLogger("events")

ID_RE = re.compile(r"^\d{8}_\d{6}_(fight|zone|lost|cover)_[0-9a-f]{4}$")
MIN_WRONG, MAX_LEVEL = 3, 95  # số lần báo nhầm cần có để gợi ý; mức cao nhất của thanh ngưỡng
_FIELDS = {f.name for f in fields(AlertEvent)}


def new_id(kind: str, t_wall: float) -> str:
    return f"{time.strftime('%Y%m%d_%H%M%S', time.localtime(t_wall))}_{kind}_{secrets.token_hex(2)}"


class EventLog:
    def __init__(self, folder: Path = ALERTS_DIR):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self._file = folder / "events.jsonl"
        self._lock = threading.RLock()
        self._events: dict[str, AlertEvent] = {}
        self._stuck: set[Path] = set()
        self.on_change: Callable[[str, dict], None] = lambda kind, event: None
        self._load()

    def _load(self) -> None:
        for tmp in self.folder.glob("*.tmp.mp4"):
            if ID_RE.match(tmp.name.removesuffix(".tmp.mp4")):
                tmp.unlink(missing_ok=True)
        try:
            lines = self._file.read_text("utf-8").splitlines()
        except FileNotFoundError:
            return
        except (OSError, UnicodeDecodeError) as e:
            log.error("Không đọc được nhật ký: %s", e)
            return
        for line in lines:
            try:
                d = json.loads(line)
                e = AlertEvent(**{k: v for k, v in d.items() if k in _FIELDS})
            except (ValueError, TypeError, AttributeError):
                log.warning("Bỏ qua một dòng nhật ký hỏng")
                continue
            if not ID_RE.match(e.id) or not ID_RE.match(e.clip_id or e.id):
                continue
            if e.clip_status == "recording" or (e.clip_status == "ready" and not self._path(e).exists()):
                e.clip_status = "failed"
            self._events[e.id] = e

    def _save(self) -> None:
        text = "".join(json.dumps(asdict(e), ensure_ascii=False) + "\n" for e in self._events.values())
        try:
            write_atomic(self._file, text)
        except OSError as e:
            log.error("Không ghi được nhật ký: %s", e)

    def _path(self, e: AlertEvent) -> Path:
        return self.folder / f"{e.clip_id or e.id}.mp4"

    # ---- ghi ----
    def add(self, e: AlertEvent) -> None:
        with self._lock:
            self._events[e.id] = e
            self._save()
        self.on_change("new", asdict(e))

    def change(self, event_id: str, save: bool = True, **values) -> dict | None:
        with self._lock:
            e = self._events.get(event_id)
            if e is None:
                return None
            e = self._events[event_id] = replace(e, **values)
            if save:
                self._save()
        if save:
            self.on_change("update", asdict(e))
        return asdict(e)

    def finish_clip(self, clip_id: str, ok: bool) -> None:
        with self._lock:
            ids = [e.id for e in self._events.values() if e.clip_id == clip_id]
            if ok and not ids:  # người dùng đã xoá sự kiện trong lúc clip đang ghi
                (self.folder / f"{clip_id}.mp4").unlink(missing_ok=True)
        for i in ids:
            self.change(i, clip_status="ready" if ok else "failed")

    # ---- đọc ----
    def list(self, limit: int = 200) -> list[dict]:
        with self._lock:
            return [asdict(e) for e in sorted(self._events.values(), key=lambda e: -e.started_at)[:limit]]

    def advice(self, threshold: float) -> dict:
        """Gợi ý ngưỡng mới từ các lần ẩu đả bị đánh dấu báo nhầm. suggest là None khi chưa đủ dữ liệu hoặc nâng cũng vô ích."""
        with self._lock:
            fights = [e for e in self._events.values()
                      if e.type == "fight" and not e.is_test and e.clip_status != "recording" and e.peak_score >= threshold]
        wrong = sorted(e.peak_score for e in fights if e.wrong)
        kept = [e.peak_score for e in fights if not e.wrong]
        out = {"wrong": len(wrong), "kept": len(kept), "need": MIN_WRONG, "suggest": None, "fixes": 0, "loses": 0}
        if len(wrong) < MIN_WRONG:
            return out
        # mức thấp nhất bỏ được ít nhất hai phần ba số lần nhầm: nâng cao hơn nữa thì dễ sót đánh nhau thật
        level = math.floor(wrong[math.ceil(len(wrong) * 2 / 3) - 1]) + 1
        if level <= MAX_LEVEL:
            out.update(suggest=level, fixes=sum(p < level for p in wrong), loses=sum(p < level for p in kept))
        return out

    def clip_path(self, event_id: str) -> Path | None:
        if not ID_RE.match(event_id):
            return None
        with self._lock:
            e = self._events.get(event_id)
            if e is None or e.clip_status != "ready":
                return None
            p = self._path(e)
        return p if p.is_file() else None

    # ---- xoá ----
    def delete(self, event_id: str) -> bool:
        with self._lock:
            e = self._events.pop(event_id, None)
            if e is None:
                return False
            if not any(self._path(o) == self._path(e) for o in self._events.values()):
                self._unlink(self._path(e))
            self._save()
        self.on_change("delete", {"id": event_id})
        return True

    def _unlink(self, p: Path) -> None:
        try:
            p.unlink(missing_ok=True)
            self._stuck.discard(p)
        except OSError as e:  # trình phát đang mở file: thử lại ở lần dọn sau
            self._stuck.add(p)
            log.warning("Chưa xoá được %s: %s", p.name, e)

    def cleanup(self, cfg: Clip, now: float | None = None) -> int:
        """Xoá clip quá hạn hoặc khi tổng dung lượng vượt mức, cũ trước, chừa clip đã ghim."""
        now = time.time() if now is None else now
        with self._lock:
            for p in list(self._stuck):
                self._unlink(p)
            clips: dict[str, list[AlertEvent]] = {}
            for e in self._events.values():
                clips.setdefault(e.clip_id or e.id, []).append(e)
            sizes = {c: (self.folder / f"{c}.mp4").stat().st_size if (self.folder / f"{c}.mp4").exists() else 0
                     for c in clips}
            total, limit, doomed = sum(sizes.values()), cfg.max_gb * 1e9, []
            for c, es in sorted(clips.items(), key=lambda kv: kv[1][0].started_at):
                if any(e.pinned or e.clip_status == "recording" for e in es):
                    continue
                old = now - max(e.started_at for e in es) > cfg.keep_days * 86400
                if old or (total > limit and sizes[c]):
                    total -= sizes[c]
                    doomed += [e.id for e in es]
        for i in doomed:
            self.delete(i)
        return len(doomed)
