"""Cài thư viện và mô hình. setup.bat gọi file này bằng Python trong .venv."""
import hashlib
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "models"
TORCH = ["torch==2.11.0", "torchvision==0.26.0"]
TORCH_INDEX = "https://download.pytorch.org/whl/"
MODEL_URL = "https://github.com/ultralytics/assets/releases/download/v8.4.0/"


def say(tag: str, text: str) -> None:
    print(f"[{tag}] {text}", flush=True)


def pip(*args: str) -> bool:
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *args]
    return subprocess.run(cmd, cwd=ROOT).returncode == 0


def check(*args: str) -> bool:
    return subprocess.run([sys.executable, str(ROOT / "tools" / "check_env.py"), *args], cwd=ROOT).returncode == 0


def has_nvidia() -> bool:
    exe = shutil.which("nvidia-smi")
    return bool(exe) and subprocess.run([exe, "-L"], capture_output=True).returncode == 0


def install_torch() -> bool:
    gpu = has_nvidia()
    say("..", "Tìm thấy card NVIDIA" if gpu else "Không có card NVIDIA, sẽ dùng CPU")
    if check("--gpu" if gpu else "--torch"):
        say("ĐẠT", "PyTorch đã có sẵn và chạy được")
        return True
    for tag in ("cu128", "cu126") if gpu else ():
        say("..", f"Cài PyTorch {tag}, tải khoảng 2.8 GB, chờ vài phút")
        if pip("--force-reinstall", *TORCH, "--index-url", TORCH_INDEX + tag) and check("--gpu"):
            return True
        say("..", f"Bản {tag} không chạy được trên card này, thử bản khác")
    say("..", "Cài PyTorch bản CPU")
    extra = ["--force-reinstall"] if gpu else []
    return pip(*extra, *TORCH, "--index-url", TORCH_INDEX + "cpu") and check("--torch")


def sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def get_models() -> bool:
    for line in (MODELS / "SHA256SUMS.txt").read_text("utf-8").splitlines():
        want, name = line.split()
        dst = MODELS / name
        if dst.exists() and sha256(dst) == want:
            say("ĐẠT", f"{name} đã có")
            continue
        tmp = dst.with_suffix(".tmp")
        say("..", f"Tải {name}")
        try:
            with urllib.request.urlopen(MODEL_URL + name, timeout=60) as r, tmp.open("wb") as f:
                shutil.copyfileobj(r, f)
        except OSError as e:
            say("HỎNG", f"Không tải được {name}: {e}. Kiểm tra mạng rồi chạy lại.")
            return False
        if sha256(tmp) != want:
            tmp.unlink()
            say("HỎNG", f"{name} tải về không đúng mã kiểm tra, đã xoá để an toàn.")
            return False
        tmp.replace(dst)
        say("ĐẠT", name)
    return True


def main() -> int:
    if len(str(ROOT)) > 110:
        say("CHÚ Ý", f"Đường dẫn thư mục dài {len(str(ROOT))} ký tự, có thể vượt giới hạn 260 của Windows. "
                     "Nếu cài lỗi, chuyển dự án ra chỗ ngắn hơn, ví dụ C:\\GiamSat")
    if not install_torch():
        say("HỎNG", "Không cài được PyTorch. Kiểm tra mạng và dung lượng ổ đĩa (cần khoảng 8 GB trống).")
        return 1
    say("..", "Cài các thư viện còn lại")
    if not pip("-r", "requirements.txt"):
        say("HỎNG", "Không cài được thư viện. Kiểm tra mạng rồi chạy lại.")
        return 1
    if not get_models():
        return 1
    return 0 if check() else 1


if __name__ == "__main__":
    sys.exit(main())
