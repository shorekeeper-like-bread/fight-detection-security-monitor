"""Kiểm tra môi trường. --gpu: chỉ thử GPU; --torch: chỉ thử PyTorch CPU; không tham số: kiểm đủ."""
import hashlib
import subprocess
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def conv(device: str, half: bool) -> bool:
    """Chạy một phép tích chập thật: is_available() vẫn True khi PyTorch không hỗ trợ đời card."""
    import torch

    dtype = torch.float16 if half else torch.float32
    x = torch.rand(1, 3, 64, 64, device=device, dtype=dtype)
    y = torch.nn.functional.conv2d(x, torch.rand(8, 3, 3, 3, device=device, dtype=dtype))
    return bool(torch.isfinite(y).all().item())


def gpu_ok() -> bool:
    try:
        import torch

        return torch.cuda.is_available() and conv("cuda", False)
    except Exception as e:
        print(f"[..] GPU chưa dùng được: {type(e).__name__}")
        return False


def torch_ok() -> bool:
    try:
        return conv("cpu", False)
    except Exception as e:
        print(f"[..] PyTorch chưa dùng được: {type(e).__name__}")
        return False


def c_python():
    v = sys.version_info
    return (3, 11) <= v[:2] <= (3, 13), f"{v.major}.{v.minor}.{v.micro}", "Cài Python 3.12 rồi chạy lại setup.bat"


def c_packages():
    bad = []
    for line in (ROOT / "requirements.txt").read_text("utf-8").splitlines():
        name, _, want = line.partition("==")
        if not name or name.startswith("#"):
            continue
        try:
            got = metadata.version(name)
        except metadata.PackageNotFoundError:
            got = None
        if got is None or (want and got != want):
            bad.append(f"{name} cần {want or 'có'}, đang {got}")
    cv = [d.metadata["Name"] for d in metadata.distributions() if (d.metadata["Name"] or "").startswith("opencv")]
    if len(cv) != 1:
        bad.append(f"phải có đúng một gói OpenCV, đang có {cv}")
    return not bad, "; ".join(bad) or "đủ, đúng phiên bản", "Chạy lại setup.bat"


def c_device():
    import torch

    if gpu_ok():
        return True, f"GPU {torch.cuda.get_device_name(0)}, FP16 {'tốt' if conv('cuda', True) else 'hỏng, sẽ dùng FP32'}", ""
    return torch_ok(), "CPU (chậm hơn, dùng ảnh 480)", "Chạy lại setup.bat"


def c_models():
    bad = []
    for line in (ROOT / "models" / "SHA256SUMS.txt").read_text("utf-8").splitlines():
        want, name = line.split()
        p = ROOT / "models" / name
        if not p.exists():
            bad.append(f"thiếu {name}")
        elif hashlib.sha256(p.read_bytes()).hexdigest() != want:
            bad.append(f"{name} sai mã kiểm tra")
    return not bad, "; ".join(bad) or "đủ, đúng mã SHA-256", "Chạy lại setup.bat để tải lại"


def c_video():
    """Ghi thử một clip H.264 vào alerts/ rồi đọc lại, để chắc đường dẫn có dấu không gây lỗi."""
    import cv2
    import imageio_ffmpeg

    out = ROOT / "alerts" / "_check.mp4"
    out.parent.mkdir(exist_ok=True)
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "lavfi", "-i",
           "color=black:s=320x180:r=25:d=0.4", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=60)
        cap = cv2.VideoCapture(str(out))
        ok = r.returncode == 0 and cap.read()[0]
        cap.release()
    finally:
        out.unlink(missing_ok=True)
    return ok, "ghi và đọc H.264 được" if ok else r.stderr.decode("utf-8", "replace")[-200:], \
        "Phần mềm diệt virus có thể đang chặn ffmpeg"


def c_font():
    fonts = [f for f in ("segoeui.ttf", "arial.ttf") if (Path("C:/Windows/Fonts") / f).exists()]
    return bool(fonts), ", ".join(fonts) or "không có", "Cài lại phông Segoe UI hoặc Arial"


def main() -> int:
    if "--gpu" in sys.argv:
        return 0 if gpu_ok() else 1
    if "--torch" in sys.argv:
        return 0 if torch_ok() else 1
    checks = [("Python", c_python), ("Thư viện", c_packages), ("Tính toán", c_device),
              ("Mô hình", c_models), ("Ghi video", c_video), ("Phông chữ", c_font)]
    failed = 0
    print("\nKẾT QUẢ KIỂM TRA")
    for name, fn in checks:
        try:
            ok, info, fix = fn()
        except Exception as e:
            ok, info, fix = False, f"{type(e).__name__}: {e}", "Chạy lại setup.bat"
        failed += not ok
        print(f"  [{'ĐẠT ' if ok else 'HỎNG'}] {name:10s} {info}" + ("" if ok else f"\n         Cách sửa: {fix}"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
