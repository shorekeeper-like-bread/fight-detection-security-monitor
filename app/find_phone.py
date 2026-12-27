"""Tìm điện thoại đang mở app camera trong mạng nội bộ. Chỉ chạy khi người dùng bấm nút, chỉ dò địa chỉ riêng."""
from __future__ import annotations

import ipaddress
import socket
import time
from concurrent.futures import ThreadPoolExecutor

APPS = {8080: "IP Webcam", 4747: "DroidCam"}
LAN = [ipaddress.ip_network(n) for n in ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12")]
KNOCK_S, ASK_S, MAX_NETS = 0.6, 2.0, 4


def my_addresses() -> list[str]:
    """Địa chỉ của máy này trong các mạng nội bộ, bỏ mạng ảo kiểu Tailscale (100.x) và địa chỉ tự cấp (169.254.x)."""
    try:
        ips = socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        return []
    return [i for i in dict.fromkeys(ips) if any(ipaddress.ip_address(i) in n for n in LAN)][:MAX_NETS]


def _open(host: str, port: int) -> bool:
    try:
        socket.create_connection((host, port), KNOCK_S).close()
        return True
    except OSError:
        return False


def ask(host: str, port: int) -> dict | None:
    """Hỏi /video và chỉ đọc phần đầu câu trả lời, không nhận hình. Trả None nếu không giống camera."""
    head, end = b"", time.monotonic() + ASK_S
    try:
        with socket.create_connection((host, port), ASK_S) as s:
            s.settimeout(ASK_S)
            s.sendall(f"GET /video HTTP/1.1\r\nHost: {host}:{port}\r\nConnection: close\r\n\r\n".encode())
            while b"\r\n\r\n" not in head and len(head) < 4096 and time.monotonic() < end:
                part = s.recv(512)
                if not part:
                    break
                head += part
    except OSError:
        if not head:
            return None
    lines = head.split(b"\r\n\r\n")[0].decode("latin-1").lower().split("\r\n")
    first = lines[0].split(" ")
    if not first[0].startswith("http/") or len(first) < 2:
        return None
    kind = next((x for x in lines if x.startswith("content-type:")), "")
    locked = first[1] == "401"
    if not locked and not (first[1] == "200" and "multipart/x-mixed-replace" in kind):
        return None
    return {"url": f"http://{host}:{port}/video", "app": APPS.get(port, "Camera"), "locked": locked}


def find_phones(mine: list[str] | None = None, ports: tuple[int, ...] = tuple(APPS)) -> dict:
    """Gõ cửa 254 địa chỉ cạnh máy này ở hai cổng quen thuộc, rồi hỏi từng nơi trả lời. Mất vài giây."""
    mine = my_addresses() if mine is None else mine
    nets = dict.fromkeys(ipaddress.ip_network(f"{ip}/24", strict=False) for ip in mine)
    doors = [(str(h), p) for n in nets for h in n.hosts() if str(h) not in mine for p in ports]
    with ThreadPoolExecutor(256, "find-phone") as pool:
        up = [d for d, ok in zip(doors, pool.map(lambda d: _open(*d), doors)) if ok]
        found = [r for r in pool.map(lambda d: ask(*d), up) if r]
    return {"found": sorted(found, key=lambda r: r["locked"]), "networks": [str(n) for n in nets]}
