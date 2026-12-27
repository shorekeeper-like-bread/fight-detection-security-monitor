"""Hộp thoại chọn video của Windows, chạy ở tiến trình riêng để không làm treo máy chủ.

Video được mở tại chỗ bằng đường dẫn, không upload qua trình duyệt (bất biến B4).
"""
from __future__ import annotations

import json
import subprocess
import sys

from app.types import VIDEO_TYPES


def pick(timeout: float = 300) -> str:
    """Trả đường dẫn đã chọn, hoặc chuỗi rỗng nếu người dùng huỷ."""
    from app import ROOT
    r = subprocess.run([sys.executable, "-X", "utf8", "-m", "app.pick_file"], capture_output=True, timeout=timeout,
                       cwd=ROOT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode:
        raise RuntimeError("Không mở được hộp thoại chọn file")
    return json.loads(r.stdout.decode("ascii"))


def _dialog() -> None:
    import tkinter
    from tkinter import filedialog
    root = tkinter.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    path = filedialog.askopenfilename(parent=root, title="Chọn video để kiểm tra",
                                      filetypes=[("Video", " ".join("*" + x for x in VIDEO_TYPES))])
    root.destroy()
    print(json.dumps(path or ""))


if __name__ == "__main__":
    _dialog()
