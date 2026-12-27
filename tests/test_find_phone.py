"""Tìm điện thoại trong mạng nội bộ, nhớ địa chỉ, và gợi ý ngưỡng từ các lần báo nhầm."""
import socket
import threading

import pytest

from app import find_phone
from app.config import SettingsStore
from app.events import EventLog, new_id
from app.types import AlertEvent
from tests.helpers import FakeCamera


def test_camera_is_recognised_with_and_without_password():
    for auth in (None, "a:b"):
        cam = FakeCamera(auth=auth)
        r = find_phone.ask("127.0.0.1", cam.port)
        cam.close()
        assert r == {"url": cam.url, "app": "Camera", "locked": bool(auth)}


@pytest.mark.parametrize("reply", [b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n<h1>modem</h1>", b"SSH-2.0-x\r\n",
                                   b"", b"HTTP/1.1 404 Not Found\r\n\r\n"])
def test_other_devices_are_ignored(reply):
    s = socket.create_server(("127.0.0.1", 0))

    def serve():
        c, _ = s.accept()
        with c:
            c.recv(1000)
            c.sendall(reply)
    threading.Thread(target=serve, daemon=True).start()
    assert find_phone.ask("127.0.0.1", s.getsockname()[1]) is None
    s.close()


def test_scan_finds_the_camera_and_skips_this_computer():
    """Dải 127.0.0.x đều là máy này nên dùng được để giả làm mạng nhà: camera ở .1, máy tính ở .9."""
    cam = FakeCamera()
    r = find_phone.find_phones(["127.0.0.9"], (cam.port,))
    assert [x["url"] for x in r["found"]] == [cam.url] and r["networks"] == ["127.0.0.0/24"]
    assert find_phone.find_phones(["127.0.0.1"], (cam.port,))["found"] == []
    cam.close()
    assert find_phone.find_phones([]) == {"found": [], "networks": []}


def test_only_home_networks_are_scanned(monkeypatch):
    ips = ["192.168.0.104", "100.88.1.2", "169.254.3.4", "8.8.8.8", "10.0.0.5"]
    monkeypatch.setattr(find_phone.socket, "gethostbyname_ex", lambda _: ("", [], ips))
    assert find_phone.my_addresses() == ["192.168.0.104", "10.0.0.5"]


def test_address_with_secrets_is_never_remembered(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    store.patch({"ui": {"last_url": "http://192.168.0.7:8080/video"}})
    for bad in ("http://a:b@192.168.0.7/video", "http://192.168.0.7/v?pwd=x", "rtsp://1.2.3.4/user=a_password=b", "file:///c"):
        with pytest.raises(ValueError):
            store.patch({"ui": {"last_url": bad}})
    assert store.current.ui.last_url == "http://192.168.0.7:8080/video"


def fights(log, peaks, wrong=False, **kw):
    for p in peaks:
        log.add(AlertEvent(new_id("fight", 1.8e9), "fight", 1.8e9, 1.8e9, p, clip_status="failed", wrong=wrong, **kw))


def test_threshold_advice(tmp_path):
    log = EventLog(tmp_path)
    fights(log, [76, 78], wrong=True)
    fights(log, [99], wrong=True, is_test=True)  # lần thử không được tính
    assert log.advice(75)["wrong"] == 2 and log.advice(75)["suggest"] is None
    fights(log, [90.4], wrong=True)
    fights(log, [77, 96])
    a = log.advice(75)
    assert (a["suggest"], a["fixes"], a["wrong"], a["loses"], a["kept"]) == (79, 2, 3, 1, 2)
    assert log.advice(79)["suggest"] is None  # đã nâng rồi thì thôi gợi ý
    assert EventLog(tmp_path).advice(75) == a  # dấu báo nhầm còn sau khi khởi động lại
    high = EventLog(tmp_path / "b")
    fights(high, [97, 98, 99], wrong=True)
    assert high.advice(75)["suggest"] is None and high.advice(75)["wrong"] == 3
