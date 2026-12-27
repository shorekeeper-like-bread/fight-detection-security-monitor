# MASTER PROMPT v2.0: Phát hiện ẩu đả và xâm nhập vùng cấm bằng khung xương ẩn danh

> Ngày 2026-12-24. Thay thế toàn bộ prompt gốc. Dùng cho Claude Code, hoặc AI khác khi cần làm tiếp.
>
> **[đo]** là số đã đo trên đúng máy của người dùng. **[mô phỏng]** là số đã thử trên khung xương tổng hợp (Phụ lục A). Số không có ký hiệu là giá trị thiết kế, phải đo lại khi làm.

---

## 0. Vai trò và cách làm việc

Bạn là kỹ sư trưởng về thị giác máy tính và bảo mật quyền riêng tư. Bạn xây một ứng dụng chạy thật trên máy Windows 11 của một người dùng phổ thông, nói tiếng Việt. Người này chỉ bấm đúp `setup.bat`, `run.bat`, nối camera điện thoại rồi dùng, không sửa mã.

1. Chỉ bắt đầu viết mã khi người dùng nhắn **"OK, code đi"**.
2. Làm theo thứ tự phase ở Mục 16. Hết mỗi phase thì chạy test của phase đó, sửa tới khi đạt rồi mới sang phase sau.
3. Mỗi file là mã hoàn chỉnh chạy được: không `TODO`, không `...` thay nội dung, không hàm rỗng, không số liệu giả. Nếu có công cụ ghi file thì ghi thẳng vào thư mục dự án. Nếu chỉ chat được thì xuất trọn từng file theo cây ở Mục 4.2.
4. API của Ultralytics, FastAPI và OpenCV đổi theo phiên bản. Kiểm tra chữ ký hàm trong bản đã cài trước khi gọi, vì trí nhớ của bạn có thể cũ.
5. Các bất biến ở Mục 3 không được nới lỏng, kể cả để chạy nhanh hơn hay dễ gỡ lỗi hơn. Nếu người dùng hoặc tình huống đòi phá một bất biến thì dừng lại, nói rõ hậu quả và hỏi.
6. Báo cáo đúng sự thật: test hỏng thì dán kết quả, chưa chạy thì nói chưa chạy. Không tuyên bố độ chính xác trên video thật khi chưa đo trên video thật.
7. Cập nhật `HANDOFF.md` (tiếng Việt) sau mỗi phase để phiên khác làm tiếp được.
8. Tên biến, hàm, file mã bằng tiếng Anh. Chữ người dùng nhìn thấy bằng tiếng Việt có dấu.
9. Báo cáo với người dùng bằng tiếng Việt, từ ngữ phổ thông. Hết mỗi phase viết tối đa 8 dòng: xong gì, test đạt bao nhiêu, còn gì chưa kiểm.

**Khi quy tắc xung đột**, theo thứ tự: bất biến bảo mật (Mục 3) > yêu cầu mới nhất của người dùng > mốc nghiệm thu (Mục 15) > chi tiết còn lại trong tài liệu này.

**Xử lý theo tình huống**

| Tình huống | Làm gì |
|---|---|
| Thiếu một chi tiết nhỏ | Chọn cách đơn giản nhất, ghi giả định vào `HANDOFF.md`, làm tiếp |
| Hai mục trong tài liệu mâu thuẫn, hoặc cần đổi hành vi người dùng nhìn thấy | Dừng, hỏi một câu ngắn kèm đề xuất |
| Test chấm điểm (A4) không đạt | So từng cảnh với Phụ lục A để tìm chỗ viết lệch công thức. Không hạ mốc, không sửa cảnh, không chỉnh tham số cho vừa hạt giống đang chạy |
| Gói hoặc API khác mô tả ở đây | Đọc mã của bản đã cài, sửa theo thực tế, ghi lại vào `HANDOFF.md` |
| Người dùng báo nhầm hoặc bỏ sót trên video thật | Hỏi xin clip hoặc mô tả góc đặt camera, chạy `tools/evaluate.py`, rồi mới chỉnh tham số |
| Người dùng muốn thêm việc ở cột "Ngoài phạm vi" | Nói chi phí và ảnh hưởng riêng tư, chờ đồng ý |

**Bẫy đã phát hiện khi soạn tài liệu này, đừng lặp lại**

- So nhịp hai người theo từng tay trái, phải: hỏng vì bước sửa lật đảo nhãn giữa chừng. Dùng `cao/thấp` ở 7.5.
- Chỉ thử cảnh nhìn thẳng: bỏ lọt lỗi tập thể dục nhìn chéo 45° báo nhầm 100%. Luôn thử đủ các góc.
- Tin rằng chúc camera xuống sẽ cứu được đòn đánh dọc ống kính: hầu như không cứu.
- Dùng `cv2.VideoWriter`, `cv2.imwrite`, `cv2.putText` cho nhanh: hỏng với đường dẫn hoặc chữ có dấu, có khi không báo lỗi.
- Cài Ultralytics trước torch: pip kéo về bản chỉ chạy CPU.

---

## 1. Mục tiêu và phạm vi

Ứng dụng giám sát chạy hoàn toàn trên máy, giao diện web tiếng Việt. Ứng dụng nhận hình từ camera điện thoại, rút ra khung xương 17 khớp, bỏ ảnh gốc, rồi phát hiện hai việc theo thời gian thực: **ẩu đả** và **xâm nhập vùng cấm ảo**. Khi có sự kiện thì hú còi và lưu clip khung xương trên nền đen.

| Trong phạm vi | Ngoài phạm vi (không tự thêm) |
|---|---|
| Camera Wi-Fi, USB, file video | Nhiều camera cùng lúc |
| Chấm điểm ẩu đả bằng công thức ở Mục 7 | Train mô hình học sâu |
| Vùng cấm đa giác, thời gian lảng vảng | Nhận dạng khuôn mặt, nhận lại người theo ngoại hình |
| Clip khung xương H.264, nhật ký, phát lại | Ghi âm, gửi cảnh báo ra Internet |
| Giao diện để cắm mô hình học sâu sau này (Mục 14) | Tự tải bộ dữ liệu |

---

## 2. Môi trường đã đo và phiên bản ghim

Máy đích [đo]: Windows 11 Home 26300, i7-14650HX, RAM 32 GB, RTX 5050 Laptop 8 GB (Blackwell, `sm_120`), driver 591.44, Python 3.12.10 gọi được bằng `py -3.12`, không có ffmpeg trong PATH, `LongPathsEnabled=0`, bảng mã ANSI 1252. Đường dẫn dự án dài 71 ký tự, **có dấu tiếng Việt và dấu cách**. Ứng dụng vẫn phải chạy trên máy Windows khác, có hoặc không có GPU.

| Gói | Bản ghim | Ghi chú |
|---|---|---|
| torch / torchvision | 2.11.0 / 0.26.0 | Chọn index ở Mục 13. Bản `cu128` chạy được trên RTX 5050 [đo] |
| ultralytics | 8.4.218 | Đã chạy trên máy này. Giấy phép AGPL-3.0 |
| lap | 0.5.14 | ByteTrack cần. Thiếu gói này thì Ultralytics tự cài từ mạng lúc đang chạy |
| numpy | 2.3.5 | Đã chạy cùng bộ trên |
| opencv-python | 4.10.0.84 | Chỉ một gói OpenCV trong `.venv`, vì hai gói sẽ ghi đè `cv2` của nhau. Bản 4.12 đòi numpy < 2.3 nên xung đột |
| imageio-ffmpeg | 0.8.2 | Kèm ffmpeg 9.0.2 có `libx264` [đo] |
| pillow | 13.0.0 | Vẽ chữ tiếng Việt |
| fastapi / uvicorn / websockets | 0.168.4 / 0.58.0 / 17.4 | Bản mới nhất ngày viết, chưa chạy thử trên máy này. Lỗi thì lùi bản và ghi lại |
| pytest / httpx | mới nhất | Chỉ để test |

Mô hình (tải từ `https://github.com/ultralytics/assets/releases/download/v8.4.0/<tên>`, kiểm SHA-256 trước khi nạp vì file `.pt` là pickle và có thể chạy mã):

| File | Byte | SHA-256 |
|---|---|---|
| `yolo11s-pose.pt` (mặc định) | 20373161 | `1060bda4a27012060eca246f9b2adeea22eabb045a1e58f8d229be29b7ebc2ba` |
| `yolo11n-pose.pt` (dự phòng CPU) | 6255593 | `869e83fcdffdc7371fa4e34cd8e51c838cc729571d1635e5141e3075e9319dc0` |

Tốc độ kiến trúc trên máy này [đo, trọng số ngẫu nhiên]: `11s` 640 FP16 GPU 8.3 ms, 960 GPU 10.5 ms. CPU: `11s` 480 là 39.7 ms, `11n` 480 là 21.7 ms.

---

## 3. Bất biến bảo mật

Các bất biến được kiểm ở A1, A2, A3, A9, A10 và A15 (Mục 15).

- **B1. Bức tường pixel.** Pixel gốc chỉ tồn tại trong `capture.py`, `pose.py` và `privacy.py`. Mọi module còn lại chỉ nhận `SkeletonPacket` (toàn số). Module ghi clip không bao giờ cầm ảnh thì không lỗi lập trình nào làm lộ ảnh được.
- **B2. Bộ đệm chỉ chứa số.** Ring buffer lưu `SkeletonPacket`, không lưu khung hình nào, kể cả khung nền đen. Clip được vẽ lại từ số lúc xuất. Cách này còn giảm RAM từ khoảng 830 MB (300 khung 720p) xuống còn vài MB.
- **B3. Đĩa chỉ nhận thứ được phép.** Tiến trình chỉ ghi vào `alerts/` (clip nền đen, nhật ký), `config/`, `logs/`, `models/`. Không dùng `save=True`, `save_crop`, `plot()`, `imwrite`.
- **B4. Không upload video.** File test được mở tại chỗ bằng đường dẫn. Upload qua trình duyệt sẽ tạo bản sao có mặt người trong `%TEMP%`.
- **B5. Xoá trắng khung gốc.** Sau khi suy luận và tạo xong khung hiển thị, gọi `frame.fill(0)` rồi trả về kho 3 buffer dùng lại. Không giữ tham chiếu tới `results`, vì `results.orig_img` trỏ vào ảnh gốc.
- **B6. Khởi động an toàn.** Khởi động lại hoặc đổi nguồn thì quay về "Ẩn danh tuyệt đối". Chế độ hiển thị và chế độ Solo không lưu vào cấu hình.
- **B7. Lỗi thì đóng.** Bước ẩn danh ném lỗi thì phát khung đen. Luồng MJPEG chỉ nhận kiểu `SafeFrame`, và chỉ `render.py` với `privacy.py` tạo được kiểu này.
- **B8. Chỉ máy này xem được.** Bind `127.0.0.1`, kiểm `Host` và `Origin`, gửi `Cache-Control: no-store` và `Cross-Origin-Resource-Policy: same-origin`. Một trang web lạ đang mở trong trình duyệt vẫn gọi được tới `127.0.0.1` nếu không kiểm.
- **B9. Không gọi mạng ngoài khi chạy.** Trước khi import Ultralytics, đặt `YOLO_OFFLINE=true`, `YOLO_AUTOINSTALL=false`, `YOLO_CONFIG_DIR` trỏ vào `config/ultralytics/`; sau đó `settings.update({"sync": False})`. Ultralytics mặc định gửi thống kê sử dụng về Google Analytics [đã đọc mã nguồn 8.4.218]. Tắt `/docs`, `/redoc`, `/openapi.json` của FastAPI vì trang docs tải từ CDN. Đặt CSP `default-src 'self'`.
- **B10. Không dùng đặc trưng ngoại hình.** Không ReID, không nhận dạng mặt, không lưu embedding. Giữ ID chỉ bằng hình học khung xương.
- **B11. Không âm thanh.** Không mở, không ghi luồng âm thanh.
- **B12. Giấu thông tin nguồn.** Mật khẩu camera chỉ nằm trong RAM, che thành `***` trong log, giao diện và WebSocket. Nhật ký sự kiện chỉ ghi loại nguồn, không ghi URL hay tên file.
- **B13. Plugin chỉ nhận số.** Giao diện mô hình học sâu nhận tensor khung xương, không nhận ảnh.

**Phải nói thật với người dùng** trong `HUONG_DAN_NHANH.md` và ở chú thích nút chế độ:
- Khung xương ẩn hình ảnh, chưa phải ẩn danh tuyệt đối. Một nghiên cứu (arXiv 2111.15129) đoán đúng giới tính khoảng 87% và nhận lại người khoảng 80% chỉ từ dữ liệu khung xương. Vì vậy clip vẫn phải có hạn lưu.
- Ảnh gốc vẫn đi qua RAM, GPU và bộ giải mã. Windows có thể đẩy RAM ra pagefile hoặc file ngủ đông.
- Luồng từ điện thoại sang máy tính là ảnh gốc chưa mã hoá. Ai cùng Wi-Fi và biết địa chỉ có thể xem nếu app camera không đặt mật khẩu.

---

## 4. Kiến trúc

### 4.1 Luồng dữ liệu

```
camera ─▶ T1 Grabber (giữ 1 khung mới nhất)
             │ pixel gốc
             ▼
          T2 Pipeline: pose ─▶ identity ─▶ analyzer ─▶ zones
             │ pixel gốc                      │ SkeletonPacket (chỉ số)
             ▼                                ├─▶ render (nền đen) ──▶ SafeFrame ─┐
          privacy (2 chế độ căn góc) ─▶ SafeFrame ────────────────────────────────┤
             │                                ├─▶ ring 15 s ─▶ T3 Recorder ─▶ MP4  │
          frame.fill(0)                       └─▶ telemetry ───────────────────────┤
                                                                                  ▼
                                              T4 Uvicorn: MJPEG, API, WebSocket, web
```

| Luồng | Việc | Quy tắc |
|---|---|---|
| T1 Grabber (`CameraGrabberThread`) | Đọc camera liên tục, ghi đè ô chứa 1 khung | Tự nối lại, không bao giờ chặn T2 |
| T2 Pipeline | Mọi tính toán theo từng khung | Lỗi một khung thì ghi log và chạy tiếp; 30 lỗi liên tiếp thì dừng nguồn và báo |
| T3 Recorder | Vẽ và mã hoá clip từ hàng đợi | Không làm chậm T2 |
| T4 Web | asyncio | Nhận dữ liệu từ T2 qua `call_soon_threadsafe` |

### 4.2 Cây thư mục

```
<gốc dự án>/
├─ setup.bat · run.bat
├─ requirements.txt            (không chứa torch)
├─ HUONG_DAN_NHANH.md · HANDOFF.md · .gitignore
├─ docs/   MASTER_PROMPT.md · PHAN_BIEN_PROMPT.md
├─ app/
│  ├─ main.py                  biến môi trường offline, khởi động các luồng, mở trình duyệt
│  ├─ config.py                Settings (pydantic), nạp và lưu nguyên tử
│  ├─ types.py                 PersonPose, SkeletonPacket, SafeFrame, AnalyzerOutput, AlertEvent
│  ├─ pipeline.py              vòng lặp T2, đồng hồ, reset
│  ├─ capture.py               Grabber, quét USB, nguồn file, xoay và lật hình
│  ├─ pick_file.py             hộp thoại chọn file của Windows, chạy tiến trình riêng
│  ├─ pose.py                  chọn thiết bị, nạp YOLO, track, khử trùng khung xương
│  ├─ filters.py               One-Euro, sửa lật trái/phải, kiểm độ dài xương
│  ├─ identity.py              giữ ID logic, bóng ma
│  ├─ analyzers/  base.py · kinetic.py · registry.py
│  ├─ zones.py                 đa giác, thời gian lảng vảng
│  ├─ privacy.py               2 chế độ căn góc
│  ├─ render.py                vẽ khung xương, chữ Việt bằng Pillow
│  ├─ recorder.py              ring buffer, ghi H.264
│  ├─ events.py                nhật ký, ghim, dọn clip quá hạn
│  ├─ watchdog.py              báo khi camera mất tín hiệu, bị che
│  ├─ alarm.py                 còi dự phòng của máy, chống ngủ máy
│  ├─ server.py                API, MJPEG, WebSocket, lớp bảo vệ
│  └─ web/  index.html · app.css · app.js
├─ tools/  check_env.py · evaluate.py
├─ tests/  synth.py · test_scoring.py · test_identity.py · test_zones.py · test_recorder.py
│          test_privacy.py · test_capture.py · test_api.py
├─ models/  *.pt · SHA256SUMS.txt
├─ config/  settings.json · zones.json · bytetrack.yaml
├─ alerts/  <id>.mp4 · events.jsonl
└─ logs/    app.log (xoay vòng 5 × 2 MB)
```

### 4.3 Hợp đồng dữ liệu

| Kiểu | Trường | Ràng buộc |
|---|---|---|
| `PersonPose` | `track_id`, `kpts` (17,2) float32 px, `conf` (17,) float32, `box` xyxy px, `is_ghost` | Bất biến. Sai kích thước mảng thì ném `TypeError`, nên ảnh không chui vào được |
| `SkeletonPacket` | `t_media`, `t_wall`, `width`, `height`, `persons`, `score`, `state`, `pairs`, `zone_states` | Bất biến, không trường nào chứa ảnh. Các trường từ `score` trở đi điền bằng `dataclasses.replace` sau khi chấm điểm |
| `SafeFrame` | `bgr` uint8, `mode` | Chỉ `render.py` và `privacy.py` tạo |
| `AnalyzerOutput` | `score` 0–100, `pairs` [(id_a, id_b, điểm)], `features` (vận tốc, gia tốc 6 khớp của từng ID), `latency_ms` | |
| `AlertEvent` | `id`, `type` (`fight`, `zone`, `lost`, `cover`), `started_at`, `ended_at`, `peak_score`, `zone_name`, `is_test`, `pinned`, `clip_status` (`recording`, `ready`, `failed`, `none`) | `id` dạng `YYYYMMDD_HHMMSS_<loại>_<4 hex>` |

### 4.4 Đồng hồ

Mọi vận tốc, bộ lọc và bộ đếm dùng `t_media`, không dùng số khung.
- Camera thật: `time.perf_counter()` lúc lấy khung.
- File video: chỉ số khung chia fps gốc. Phát theo tốc độ thật; máy chậm thì bỏ khung. Bấm Pause thì đồng hồ đứng.
- Lặp lại video, đổi nguồn, đổi kích thước khung: đóng và lưu clip đang ghi, rồi reset tracker, identity, analyzer, zones và ring buffer. Nếu không, cú nhảy từ khung cuối về khung đầu tạo vận tốc khổng lồ và báo động giả.

---

## 5. Nguồn hình

1. **Wi-Fi.** Ô nhập URL (`http://<ip>:8080/video`, `http://<ip>:4747/video`, `rtsp://...`) và hai ô tên đăng nhập, mật khẩu riêng. Chỉ nhận `http`, `https`, `rtsp`.
2. **Báo lỗi dễ hiểu.** Trước khi mở bằng OpenCV, thử một kết nối ngắn (tối đa 3 giây) để phân biệt: từ chối kết nối (app chưa bấm Start), hết giờ (khác Wi-Fi hoặc router chặn thiết bị nói chuyện với nhau), 401 (sai mật khẩu).
3. **Timeout bắt buộc.** Mở bằng `CAP_FFMPEG` kèm `CAP_PROP_OPEN_TIMEOUT_MSEC=3000` và `CAP_PROP_READ_TIMEOUT_MSEC=3000`. Không đặt thì `read()` treo đúng 30.0 giây khi rớt mạng; đặt rồi còn 3.1 giây [đo, OpenCV 4.10 và 5.1]. Thiếu bước này thì yêu cầu nối lại mỗi 2 giây không thể đạt.
4. **Nối lại.** Mất tín hiệu thì chờ 2 giây rồi mở lại, lặp mãi tới khi người dùng bấm Dừng. Mỗi nguồn chỉ mở một kết nối.
5. **Chống trễ.** Grabber đọc liên tục và chỉ giữ khung mới nhất: trễ 18 ms so với 473 ms khi đọc tuần tự [đo, luồng MJPEG giả].
6. **USB.** Nút "Quét camera" thử index 0..5 bằng `CAP_DSHOW` trong luồng riêng, tối đa 3 giây mỗi index, trả về độ phân giải. Index đang phát thì báo "đang dùng", không mở lại. Khi mở thì xin 1280×720, 30 fps, MJPG.
7. **File.** Nút "Chọn video" mở hộp thoại Windows do máy chủ gọi (`pick_file.py`), nhận `.mp4`, `.mov`, `.avi`, `.mkv`, `.webm`, `.m4v`, `.3gp`. Có Pause và Loop. `cv2.VideoCapture` đọc được đường dẫn tiếng Việt [đo].
8. **Xoay và lật.** Nút xoay 0/90/180/270 và lật ngang, vì điện thoại dựng dọc cho hình nằm ngang và mô hình pose kém hẳn với người nằm ngang. Đổi xoay hoặc lật thì biến đổi luôn toạ độ vùng cấm. Quá 60% thân người trong 4 giây gần nhất nằm ngang thì trang nhắc xoay hình: để ngang, người đứng yên vẫn bị báo ẩu đả tới 4 lần trong 24 giây [đo]. Không tự tắt báo động, vì hai người vật nhau dưới đất cũng nằm ngang. **Tự xoay:** nếu từ lúc mở nguồn chưa thấy ai đứng thẳng mà trong 2 giây ít nhất 80% thân người nằm ngang cùng một phía thì tự xoay 90° cho đầu lên trên, kèm câu báo 30 giây. Đã thấy người đứng, hoặc người dùng đã tự bấm Xoay nguồn đó, thì không bao giờ tự xoay: người nằm sau đó là ngã hoặc đang vật nhau. Nối lại cùng nguồn thì dùng lại chiều xoay lần trước. Hình lộn ngược thì mô hình gần như không thấy ai: chưa từng thấy ai đứng thẳng thì cứ 3 giây chạy thử một lần trên hình lật 180 độ, ba lần liền thấy người đứng thì tự xoay. Vừa mở nguồn mà mọi người nằm ngang thì chưa chấm điểm, tối đa 3 giây, vì hình nghiêng từng cho điểm sai tới 100 [đo].
9. Trạng thái nguồn: `stopped`, `connecting`, `live`, `reconnecting`, `ended`, `error`.

---

## 6. Pose, theo dõi và giữ ID

### 6.1 Chạy mô hình

- Chọn thiết bị bằng một phép `conv2d` FP16 chạy thật trên GPU. `torch.cuda.is_available()` vẫn trả `True` khi bản PyTorch không hỗ trợ đời GPU. Kết quả có NaN (hay gặp ở dòng GTX 16) thì chạy FP32 trên GPU đó.
- Gọi `model.track(frame, persist=True, tracker=<config/bytetrack.yaml>, conf=0.10, iou=0.70, max_det=20, imgsz=640, quantize=16, save=False, show=False, verbose=False)`. Trên CPU: `imgsz=480`, bỏ `quantize`.
- `conf=0.10` để ByteTrack còn dùng được khung tin cậy thấp khi người bị che.
- Đặt `iou=0.70` tường minh. Mặc định khi dự đoán của bản này là 0.5, nên hai người ôm vật nhau dễ bị xoá mất một [đã đọc mã nguồn].
- `quantize=16` thay cho `half`, tham số đã bị khai tử.
- `boxes.id` là `None` khi khung không có người. Đó là trạng thái bình thường, không phải lỗi.
- Trên CPU, đo 10 khung sau khi làm nóng. Dưới 12 fps thì tự chuyển sang `yolo11n-pose.pt` và báo trên giao diện.
- Làm nóng mô hình bằng khung trống đúng kích thước nguồn ngay sau khi mở nguồn, vì lần chạy đầu với một kích thước mới tốn khoảng 2 giây (đã gặp ở dự án ALPR trên cùng máy).
- Tên mô hình nằm trong cấu hình. Đổi sang `yolo26s-pose.pt` chỉ cần sửa một dòng.

`bytetrack.yaml`: giữ mặc định, riêng `track_buffer: 45`. Tham số này đếm theo khung chứ không theo giây, nên việc giữ ID theo thời gian giao cho lớp 6.3.

### 6.2 Khử trùng khung xương

Hai khung xương có trung vị khoảng cách khớp dưới 0.15 L là một người bị phát hiện hai lần. Giữ cái có độ tin cậy cao hơn. Bỏ bước này thì "người đôi" sẽ thành một cặp đang giằng co.

### 6.3 Lớp giữ ID (`identity.py`)

ByteTrack chỉ nhìn chuyển động của khung bao nên hay tráo ID khi hai người quấn vào nhau. Lớp này ánh xạ ID của ByteTrack sang ID logic. Vị trí dự đoán của một người là khung xương cuối cộng vận tốc tâm thân (làm mượt: nửa cũ, nửa mới) nhân thời gian. Chi phí ghép là trung vị khoảng cách 17 khớp tới vị trí dự đoán, chia L.

1. **Sửa tráo.** Với hai ID cùng có mặt: nếu tổng chi phí khi tráo nhỏ hơn 0.5 lần tổng chi phí khi giữ nguyên, và tổng khi giữ nguyên lớn hơn 0.25, thì tráo lại ID logic.
2. **Nhận lại.** ID mới xuất hiện sẽ thừa kế ID logic đã mất không quá 2.0 giây nếu tâm thân cách vị trí cuối dưới `1.0 + 0.8·Δt` (đơn vị L) và tỉ lệ cỡ người trên 0.6. Có nhiều ứng viên thì lấy người gần nhất.
3. **Bóng ma.** Khi một người trong cặp cách nhau không quá 1.7 L bị mất, giữ khung xương cuối của họ thêm 2.0 giây và tịnh tiến theo người còn lại. Cặp vẫn được chấm điểm, nhưng bóng ma không được tính là bên ra đòn. Vẽ bóng ma mờ 40%.

---

## 7. Chấm điểm ẩu đả (`analyzers/kinetic.py`)

Đơn vị: **L** là chiều dài thân, khoảng 0.48 m với người cao 1.68 m. Vận tốc tính bằng L/s. Trục y của ảnh hướng xuống.
Ký hiệu: `kẹp(x) = min(1, max(0, x))`; `S(x; a, b) = u²(3 − 2u)` với `u = kẹp((x − a)/(b − a))`.

### 7.1 Thước đo thân

- `L_thô = |vai_giữa − hông_giữa|`, chỉ dùng khớp có độ tin cậy từ 0.35.
- Không thấy hông nào: `L_thô = max(1.25 · bề rộng vai, 2.1 · |mũi − vai_giữa|)` và hông ảo nằm dưới vai_giữa đúng 1 L. Người ngồi trước bàn rơi vào ca này. Thiếu phần dự phòng, người đang gõ phím ở chế độ Solo bị chấm khoảng 60 điểm; có dự phòng thì 0 [mô phỏng].
- `L` là phân vị 80 của `L_thô` trong 3 giây gần nhất. Lấy giá trị tức thời thì khi cúi người, thân co lại trên ảnh và vận tốc bị thổi phồng.
- `L < 30 px`: không chấm điểm người đó, hiện gợi ý "Đứng xa quá, lại gần camera hơn".
- Tâm thân `c` là trung điểm của vai_giữa và hông_giữa.

### 7.2 Làm sạch khớp, theo đúng thứ tự

1. Tâm thân nhảy nhanh hơn 12 L/s, hoặc mất dấu quá 0.5 giây: xoá lịch sử bộ lọc của người đó và tắt chấm vận tốc trong 0.15 giây.
   - **Vừa hiện lại sau khi bị che** (mất dấu hơn 0.12 giây và hơn 1.8 lần khoảng cách giữa hai khung hình, để máy chạy chậm không bị tính là bị che): làm như trên trong 0.07 giây.
   - **Khung xương nhảy sang người khác** (thấy hông, và `L_thô` vượt 1.35 L, hoặc trong 0.15 giây đổi hơn 1.35 lần): làm như trên trong 0.25 giây, và trong lúc đó cũng không tính đòn của ai đánh vào người này.
   - Trong lúc chờ, vị trí đọc được không đưa vào lịch sử, nếu không thì vừa hết chờ đã ra một cú đấm giả.
   - Lý do: video thật quay chỗ đông người báo nhầm tới 100 điểm vì hai lỗi này [đo]. Đừng tăng 0.07: chờ 0.25 giây thì cảnh đánh nhau cứ 1 giây bị che một lần chỉ còn bắt 58% thay vì 80% [mô phỏng].
2. Đổi sang toạ độ tương đối `r = (p − c)/L`. Trừ tâm thân nên đi, chạy và rung điện thoại không tạo ra điểm.
3. Sửa lật trái/phải cho từng cặp cổ tay, khuỷu, gối, cổ chân: tráo lại khi tổng khoảng cách tới vị trí trước nhỏ hơn 0.5 lần so với giữ nguyên, và tổng khi giữ nguyên lớn hơn 0.5 L.
4. Bỏ khớp có độ tin cậy dưới 0.35.
5. Bỏ cổ tay nếu cách khuỷu trên 0.85 L; bỏ cổ chân nếu cách gối trên 1.25 L.
6. One-Euro trên `r`: `min_cutoff=3.5 Hz`, `beta=1.0`, `d_cutoff=2.0 Hz`, dùng Δt thật. Khung xương để vẽ dùng bộ lọc riêng mượt hơn (`1.2`, `0.3`, `1.0`).

### 7.3 Vận tốc và động năng từng chi

- Vận tốc `u = (r(t) − r(t'))/(t − t')`, với `t'` là mẫu gần nhất có tuổi 0.055–0.25 giây.
- Mất cổ tay thì lấy 1.7 lần vận tốc khuỷu; mất cổ chân thì lấy 1.7 lần vận tốc gối. Cổ tay hay bị nhoè đúng lúc ra đòn. Mất cả hai khớp thì bỏ chi đó.
- **Bù co ngắn.** `v = |(k·u_x, u_y)|`, `k = 1/max(√(1 − min(1, s/0.9)²), 0.7)`, trong đó `s` là trung vị 0.6 giây của `|vai_trái − vai_phải|/L`. Người càng quay mặt về camera thì đòn đánh càng bị co ngắn theo chiều ngang ảnh, và bề rộng vai nhìn thấy cho biết mức co (0.9 là bề rộng vai thật tính theo L). Nhờ bước này, đòn lệch 60° được bắt 65% thay vì 34% [mô phỏng].
- Động năng chuẩn hoá: `e = kẹp((v² − v0²)/(v1² − v0²))`. Tay `v0=4.0, v1=8.0`; chân `v0=6.0, v1=10.5`.
- Khuỷu (hoặc gối) có vận tốc dưới 0.12 lần cổ tay (hoặc cổ chân) thì `e × 0.4`, vì thường là nhiễu một khớp.
- Cổ tay (hoặc cổ chân) mờ thì `e × S(độ tin cậy; 0.2, 0.6)`.
- Thanh trượt "Độ nhạy" q%: chia `v0` và `v1` cho `q/100`.
- Vẫn tính gia tốc 6 khớp và đưa vào `AnalyzerOutput` cho plugin dùng, nhưng không đưa vào điểm. Ở 10–15 fps một cú đấm chỉ có 2–3 mẫu nên gia tốc chủ yếu là nhiễu.

### 7.4 Đòn đánh của A vào B

- Chỉ chấm đòn của người đã theo dõi từ 1.0 giây, để hai bộ lọc ở 7.5 kịp có dữ liệu.
- Đầu đòn: nắm đấm = `cổ tay + 0.30·(cổ tay − khuỷu)`; bàn chân = `cổ chân + 0.25·(cổ chân − gối)`. Mất khớp cuối thì `khuỷu + 0.8·(khuỷu − vai)` hoặc `gối + 0.8·(gối − hông)`.
- Khe hở `g`: khoảng cách từ đầu đòn tới bề mặt cơ thể B, chia `L_AB = (L_A + L_B)/2`, không âm. Bề mặt gồm đoạn vai_giữa–hông_giữa bán kính 0.30 L và đầu bán kính 0.32 L (tâm là mũi, thiếu mũi thì kéo dài thân lên quá vai 0.42 L).
- `hướng = kẹp((cos θ − 0.1)/0.5)`, θ là góc giữa `u` và hướng từ đầu đòn tới điểm gần nhất trên B. Đầu đòn cách điểm đó dưới 0.12 L thì `hướng = 1`.
- `đỉnh` là giá trị lớn nhất của `e · hướng` trong 0.25 giây gần nhất, giữ riêng cho từng cặp có hướng A→B và từng chi. Lúc nắm đấm nhanh nhất thì chưa chạm, lúc chạm thì đã chậm lại, nên phải giữ đỉnh. Dùng chung đỉnh cho nhiều người thì đòn nhắm C bị tính luôn cho B đứng cạnh.
- `đánh(A→B) = max trên 4 chi của đỉnh · (1 − S(g; 0.15, 0.60))`.

### 7.5 Hai bộ lọc chống nhầm với tập thể dục, nhảy

Hai người tập cạnh nhau cách 2.2 L, nhìn chéo 45° thì trên ảnh chỉ còn cách 1.6 L, và tay dang ra quét vào người bên cạnh. Không có hai bộ lọc này, cảnh đó báo nhầm 100% [mô phỏng].

**Hai tay đối xứng**, tính cho từng người trong 1.0 giây gần nhất, `u_T` và `u_P` là vận tốc cổ tay trái, phải ở 7.3 (chưa nhân `k`):

```
đx = Σ(−u_Tx·u_Px + u_Ty·u_Py) / ( ½ Σ(|u_T|² + |u_P|²) )
e của hai tay nhân với ( 1 − S(đx; 0.25, 0.50) ),  nhân trước khi giữ đỉnh
```

Lấy `đx = 0` khi có dưới 0.5 giây dữ liệu, khi trung bình `½(|u_T|² + |u_P|²)` dưới 4, hoặc khi hai cổ tay cách nhau trung bình dưới 0.8 L. Điều kiện cuối giữ lại cảnh cầm gậy bằng hai tay bổ xuống, vốn cũng đối xứng.

**Hai người đồng bộ**, tính cho từng cặp trong 2.0 giây gần nhất, lấy mẫu lại mỗi 0.05 giây:

```
cao(t)  = max(u_Ty, u_Py)      thấp(t) = min(u_Ty, u_Py)        của từng người
đb = lớn nhất, với độ trễ từ −0.25 tới +0.25 s, của tương quan Pearson giữa [cao, thấp] của A và của B
     (trừ trung bình từng chuỗi, rồi cộng gộp tích và năng lượng của cả hai chuỗi)
```

Lấy `đb = 0` khi một trong hai có dưới 0.8 giây dữ liệu, hoặc trung bình `cao² + thấp²` của một trong hai dưới 4. Dùng `cao/thấp` thay vì trái/phải vì bước sửa lật ở 7.2 có thể đảo nhãn hai tay giữa chừng, làm phép so theo từng tay triệt tiêu. Chỉ tính khi cặp đang có `đánh > 0.1`, vì phép này tốn nhất.

Lúc đánh thật, `đx` cao nhất đo được là 0.13, còn ở những ca tập thể dục khó nhất, trung bình là 0.50–0.67 [mô phỏng].

### 7.6 Bằng chứng của một cặp

Xét tối đa 8 người lớn nhất trên ảnh và các cặp có hông cách nhau dưới 4 L.

```
sâu  = S( min(L_A, L_B)/max(L_A, L_B) ; 0.55, 0.75 )        cỡ người chênh nhiều là khác độ sâu
q    = max(đánh A→B, đánh B→A) · sâu · ( 1 − S(đb; 0.45, 0.70) )
x1   = S( q ; 0.15, 0.55 )                                  đấm, tát, đá
d    = |hông_A − hông_B| / L_AB
h    = trung bình hai người của RMS 0.8 s (trung bình |u| của 2 chi nhanh nhất, chân nhân 0.7)
w    = RMS 1.0 s của |vận tốc thân A − vận tốc thân B| / L_AB   (vận tốc thân đo trên 0.1–0.3 s)
x2   = (1 − S(d; 1.05, 1.60)) · S(h; 2.6, 5.2) · S(w; 0.45, 1.10) · sâu      vật lộn, giằng co
x    = max(x1, x2)
```

- Thanh trượt "Khoảng cách áp sát" m%: nhân 0.15, 0.60 (ở `g`) và 1.05, 1.60 (ở `d`) với `m/100`.
- `w` phân biệt giằng co với khiêu vũ hoặc ôm nhau nhảy mừng: hai người đẩy kéo nhau thì thân chuyển động ngược nhau, nhảy cùng nhau thì không.
- Hai bộ lọc ở 7.5 không áp cho `x2`: hai người túm tay nhau giằng co cũng có tay chuyển động giống nhau.
- IoU khung bao không đưa vào điểm. IoU cao cả khi ôm nhau lẫn khi đứng trước sau, nên không giúp phân biệt. Nó chỉ dùng để nhận biết chồng lấn ở Mục 9.
- Khi có bóng ma (6.3): `h` và `w` chỉ tính trên người còn thấy. Cả hai cùng mất dấu thì `x = 0`.

### 7.7 Phản ứng của nạn nhân

Một đòn được ghi nhận khi `q > 0.25`, cách đòn trước ít nhất 0.35 giây. Mỗi đòn được thưởng tối đa một lần cho mỗi loại:
- **Bật lùi:** trong 0.45 giây, thân trên (trung điểm của vai_giữa và đầu) dạt ngang ra xa kẻ đánh với tốc độ `r > 1.3 L/s`, đo trên 0.08–0.20 giây và nhân `k` của nạn nhân. Thưởng `0.15 · S(r; 1.0, 2.6)` giây.
- **Ngã gục:** trong 1.6 giây, thân nghiêng quá 55° so với phương đứng và tâm thân tụt quá 0.5 L. Thưởng 0.40 giây.

### 7.8 Tích luỹ và làm mượt

```
E(t)  = Σ min(Δt, 0.2)·x  trong 1.5 s gần nhất  +  Σ thưởng trong 1.5 s gần nhất
thô   = 100 · min(1, E / 0.5)          lấy lớn nhất trên mọi cặp
V    += (thô − V) · (1 − exp(−Δt/τ))   τ = 0.12 s khi tăng, 0.90 s khi giảm
```

Nghĩa là cần đủ **0.5 giây bằng chứng trong 1.5 giây gần nhất**, không đòi liên tục. Một cú đấm chỉ kéo dài khoảng 0.2 giây, nên điều kiện "liên tục 0.5 giây" của prompt gốc bắt được 0% ở cả bốn cảnh đấm, đá F01–F04 [mô phỏng]. Hệ số làm mượt tính theo Δt thật để 10 fps và 30 fps cho cùng kết quả.

### 7.9 Trạng thái

| Trạng thái | Vào khi | Ra khi |
|---|---|---|
| BÌNH THƯỜNG | V < 40 | |
| THEO DÕI | 40 ≤ V < ngưỡng | |
| BÁO ĐỘNG | V ≥ ngưỡng (mặc định 75) | V < ngưỡng − 25 liên tục 1 giây |

Khi BÁO ĐỘNG: khung xương các ID liên quan chuyển đỏ, có đường nối giữa hai người kèm điểm, còi hú, tạo sự kiện (Mục 10).

### 7.10 Chế độ Test 1 người

`x` là giá trị lớn nhất của `e` trên 4 chi, giữ đỉnh 0.25 giây, bỏ qua mọi điều kiện về người thứ hai và hai bộ lọc 7.5; phần tích luỹ giữ nguyên. Hiện nhãn vàng "ĐANG TEST 1 NGƯỜI" suốt thời gian bật, tự tắt sau 10 phút, sự kiện gắn cờ `is_test`. Quên tắt thì mọi cái vung tay đều báo động.

Kèm nhãn phải có câu hướng dẫn: **"Đứng nghiêng, đấm sang ngang màn hình. Đấm thẳng vào ống kính sẽ không lên điểm."** Phản xạ đầu tiên của người thử là đấm vào camera, và đòn đó gần như không tạo chuyển động trên ảnh:

| Người xoay so với mặt phẳng ảnh [mô phỏng] | 0° | 30° | 60° | 80° (đấm vào ống kính) |
|---|---|---|---|---|
| Đấm gió, thấy cả người | 100% | 100% | 89% | 0% |
| Đấm gió, chỉ thấy nửa thân trên | 100% | 100% | 44% | 0% |
| Vẫy nhẹ, đi bộ, gõ phím | 0% | 0% | 0% | 0% |

### 7.11 Mốc phải đạt

Trên 1.896 chuỗi tổng hợp mới, chưa dùng để chỉnh tham số [mô phỏng]. Góc là hướng đánh lệch khỏi mặt phẳng ảnh: 0° là đánh ngang màn hình, 90° là đánh dọc theo ống kính.

| | 0° | 30° | 45° | 60° | 75° | 90° |
|---|---|---|---|---|---|---|
| **Công thức này: bắt đúng** | **97%** | **98%** | **96%** | **72%** | **23%** | **11%** |
| **Công thức này: báo nhầm** | **0.7%** | | **0.7%** | **0.7%** | | **0.4%** |
| Prompt gốc: bắt đúng | 22% | 24% | 22% | 17% | 11% | 8% |
| Prompt gốc: báo nhầm | 12% | | 20% | 14% | | 7% |

- Hướng đánh ngẫu nhiên đều thì bắt khoảng 73%, prompt gốc khoảng 19%.
- Trễ từ lúc bắt đầu đánh tới lúc báo động (góc tới 45°): trung vị 1.2 giây, 90% số ca dưới 2.2 giây.
- Kéo thanh trượt (góc 0° và 45°, bắt đúng / báo nhầm): độ nhạy 80% cho 91/0%, 125% cho 97/3%, 160% cho 98/4%; áp sát 80% cho 97/0%, 130% cho 97/2%.
- Cột prompt gốc hiểu công thức theo nghĩa đen và dùng ngưỡng động năng tốt nhất trong 6 mức đã quét, vì prompt gốc không cho con số.

Đây là dữ liệu do máy sinh ra, **không phải độ chính xác trên video thật**. Ngân sách tính toán: tối đa 5 ms mỗi khung với 8 người, nên phải viết bằng phép tính mảng NumPy; bản thử viết bằng vòng lặp Python tốn 25 ms khi 6 người cùng vận động mạnh.

---

## 8. Vùng cấm ảo

1. **Vẽ trên nền nhìn thấy được.** Bấm "Vẽ vùng cấm" thì tạm chuyển sang chế độ căn góc, vẽ xong tự quay lại chế độ cũ. Trên nền đen người dùng không biết cửa hay lối đi nằm ở đâu.
2. Bấm chuột để đặt đỉnh; bấm lại đỉnh đầu hoặc Enter để đóng; chuột phải bỏ đỉnh cuối; Esc huỷ. Từ chối đa giác dưới 3 đỉnh, tự cắt, hoặc nhỏ hơn 0.5% khung. Tối đa 8 vùng, đặt được tên.
3. Lưu toạ độ chuẩn hoá 0–1 vào `config/zones.json`, kèm mã băm của địa chỉ nguồn (đã bỏ tên đăng nhập, mật khẩu). Nguồn khác thì ẩn vùng cũ và hiện nút "Dùng lại vùng đã vẽ", vì địa chỉ IP của điện thoại hay đổi. Quy đổi toạ độ chuột theo đúng phần ảnh đang hiển thị, tính cả viền đen và tỉ lệ màn hình.
4. **Điểm kiểm tra.** Ưu tiên cổ chân có độ tin cậy từ 0.35: một cổ chân nằm trong là tính ở trong. Chỉ khi không thấy cả hai cổ chân mới dùng trung điểm hông. Người đứng phía trước vùng cấm có hông đè lên vùng trên ảnh dù chân ở ngoài.
5. Kiểm tra bằng `cv2.pointPolygonTest()`.
6. **Đếm giờ theo ID logic.** Mất dấu dưới 0.7 giây không xoá bộ đếm. Quá `dwell_seconds` (thanh trượt 0.5–10 giây, mặc định 2) thì báo động.
7. Vùng chuyển màu: xám (trống), cam kèm đếm giờ (có người), đỏ kèm chữ "XÂM NHẬP VÙNG CẤM" (báo động).
8. Mỗi lượt vào chỉ báo một lần. Vùng sẵn sàng lại khi trống đủ 2 giây.

---

## 9. Ba chế độ hiển thị

| Chế độ | Cách làm | Giới hạn |
|---|---|---|
| **Ẩn danh tuyệt đối** (mặc định) | Nền đen (`np.zeros`), vẽ từ `SkeletonPacket`. Không đụng tới ảnh gốc | Không |
| **Làm mờ nền** (căn góc) | Thu nhỏ `INTER_AREA` xuống lưới rồi phóng to và làm mờ Gaussian. Lưới rộng tối đa 48 ô, và giảm xuống tới 24 ô để đầu to nhất không quá 6 ô. Phủ khối đặc lên đầu, vẽ khung xương lên trên | Người quen vẫn có thể đoán ra qua dáng người, nên tự quay về nền đen sau 3 phút, có đếm ngược và nút "Thêm 3 phút" |
| **Che khuôn mặt** | Danh sách trắng: bắt đầu từ ảnh đã làm mờ như trên, chỉ trả lại nét cho phần thân dưới cổ của người có vai rõ, cuối cùng phủ khối đặc lên mọi đầu | Có ghi chú "không bảo đảm khi đông người" |

- Chỉ làm mờ Gaussian cố định thì khi người đứng gần, mặt rộng vài trăm pixel vẫn nhận ra được. Thu xuống 6 ô thì thông tin mất hẳn.
- Che mặt kiểu "tìm thấy mặt thì che" sẽ lộ mặt mỗi khi AI bỏ sót. Danh sách trắng đảo lại: AI bỏ sót ai thì người đó vẫn mờ.
- Khối che đầu: tâm là trung bình mũi, mắt, tai; thiếu thì suy từ vai. Bán kính 0.55 L. Người vừa mất dấu vẫn được che thêm 1 giây với bán kính lớn gấp rưỡi. Hai người chồng nhau (IoU trên 0.15) thì không trả lại nét vùng đó.
- Hai chế độ sau chỉ để xem, không bao giờ được ghi.
- **Làm nét hình** (nút bật/tắt, mức 10–100%, mặc định bật 50%): chỉ áp cho phần đã được trả lại nét ở Che khuôn mặt, không đụng phần làm mờ và khối che đầu. Tăng nét trên độ sáng (mặt nạ Gaussian σ = 2), bỏ qua hạt dưới 2 mức xám, chặn viền vượt quá 8 mức so với điểm lân cận. Mô hình AI, điểm và clip dùng hình chưa làm nét.
- Cách vẽ: đầu là một vòng tròn, không vẽ mắt, mũi, tai. Mỗi ID một màu trong bảng 8 màu không có đỏ và cam. Đỏ chỉ dành cho báo động.
- Chữ trong ảnh vẽ bằng Pillow với `C:\Windows\Fonts\segoeui.ttf` (thiếu thì `arial.ttf`), giữ sẵn trong RAM thành ảnh nhỏ. `cv2.putText` in "XÂM NHẬP" thành dấu hỏi ở cả OpenCV 4.10 và 5.1 [đo].

---

## 10. Sự kiện và clip

1. Ring buffer giữ 15 giây `SkeletonPacket`.
2. Clip kéo từ 5 giây trước lúc kích hoạt tới 5 giây sau lần cuối còn báo động. Ngắn nhất 10 giây, dài nhất 30 giây.
   - Ẩu đả quá 30 giây thì đóng clip và mở ngay clip nối tiếp. Clip cố định 10 giây với cooldown 12 giây sẽ có khoảng trống giữa hai clip khi vụ việc kéo dài.
   - Xâm nhập vùng cấm chỉ ghi một clip cho mỗi lượt vào. Nếu nối tiếp, một người đứng yên trong vùng suốt một giờ sẽ sinh ra 120 clip giống nhau.
3. Cooldown 12 giây tính từ lúc kích hoạt, riêng cho ẩu đả và cho từng vùng cấm, chỉ chặn còi và dòng nhật ký mới. Ẩu đả quay lại trong cooldown khi clip trước đã đóng thì được ghi nhớ: hết cooldown là mở sự kiện mới dù lúc đó đã im, phần đầu lấy ngược về sát cuối clip trước (ring buffer 15 giây đủ cho việc này). Người vào lại vùng cấm trong cooldown thì hết cooldown mới báo, nếu còn ở trong.
4. Ẩu đả và xâm nhập xảy ra cùng lúc thì chung một clip, hai dòng nhật ký.
5. **Đúng tốc độ thật.** Xuất 25 fps cố định bằng cách nội suy toạ độ khớp theo `t_media`, cùng ID, khoảng trống không quá 0.3 giây. FPS vào dao động 8–30, nên ghi thẳng từng khung sẽ làm clip chạy nhanh hoặc chậm sai.
6. Vẽ lên nền đen 1280×720 giữ tỉ lệ. Ghi giờ địa phương, loại sự kiện, điểm, đa giác vùng cấm.
7. **Mã hoá** bằng `imageio-ffmpeg`: `libx264`, `yuv420p`, `crf 14`, `veryfast`, `+faststart`, không âm thanh, xoá metadata. Thêm `-x264-params no-dct-decimate=1:no-fast-pskip=1:deadzone-inter=0:deadzone-intra=0:aq-mode=0:chroma-qp-offset=-6`, vì cấu hình mặc định để lại vệt sau cánh tay vung (sáng tới 80/255), trượt mốc A1. Clip 10 giây tốn khoảng 1 giây và 0.7–1.5 MB [đo].
   Không dùng `cv2.VideoWriter`: `avc1` không mở được trong thư mục có dấu tiếng Việt, còn `mp4v` thì trình duyệt không phát [đo].
8. Ghi vào file tạm trong `alerts/` rồi `os.replace`, để giao diện không bao giờ thấy file dở dang.
9. Dòng nhật ký hiện ngay lúc kích hoạt với trạng thái "đang ghi", đổi thành "xem được" khi xong.
10. Tự xoá clip quá 30 ngày hoặc khi tổng quá 2 GB, xoá cái cũ trước, chừa clip đã ghim. Giao diện ghi rõ quy tắc này.
11. Mọi thao tác file với đường dẫn có dấu dùng `open()` và `pathlib` của Python với `encoding="utf-8"`. `cv2.imwrite` và `cv2.imread` thất bại âm thầm trong thư mục này [đo].
12. **Canh chính camera** (`watchdog.py`, chỉ cho camera, không cho video). Nền đen nên bị che ống kính trông y như phòng trống, vì vậy phải báo riêng, kèm còi ngắn, không có clip:
   - `lost`: đã từng có hình rồi mất tín hiệu từ 10 giây. Gõ sai địa chỉ lúc đầu không tính.
   - `cover`: từ 5 giây liền không còn cạnh nào rõ và không thấy người. Đo hai lần mỗi giây: thu hình về 64×36, lấy mức 99% của chênh lệch giữa hai ô cạnh nhau. Bị che cho 0–3, tường trơn trong phòng thiếu sáng từ 6, mốc là 4 [đo trên hình dựng và ảnh mẫu].
   - Hỏng lại trong 60 giây thì mở lại sự kiện cũ, không hú thêm.

---

## 11. Máy chủ web

### 11.1 API

| Phương thức | Đường dẫn | Việc |
|---|---|---|
| GET | `/api/health` | `{app, ready, model_loaded, device}`; `app` là chuỗi nhận diện để `run.bat` biết ứng dụng đã chạy |
| GET | `/api/state` | Cấu hình, nguồn, chế độ, vùng cấm |
| PUT | `/api/settings` | Sửa một phần, kiểm khoảng giá trị, áp dụng ngay |
| POST | `/api/settings/reset` | Khôi phục mặc định các thanh trượt; không đụng vùng cấm và clip |
| GET | `/api/cameras/scan` | Quét USB |
| POST | `/api/source` | `{type: url, usb hoặc file, value, username?, password?, rotate, mirror}` |
| POST | `/api/source/pick-file` | Mở hộp thoại Windows, trả đường dẫn |
| POST | `/api/source/playback` | `pause`, `resume`, `restart`, `loop` |
| POST | `/api/source/stop` | Dừng nguồn |
| PUT | `/api/display-mode` | `black`, `align`, `face`; gọi lại cùng chế độ thì tính lại 3 phút |
| PUT | `/api/solo` | Bật hoặc tắt test 1 người |
| GET, PUT | `/api/zones` | Đọc, lưu vùng cấm |
| GET | `/api/events` | 200 sự kiện gần nhất |
| GET | `/api/events/{id}/clip` | Clip, hỗ trợ `Range` để tua |
| PATCH, DELETE | `/api/events/{id}` | Ghim, xoá |
| POST | `/api/alerts/open-folder` | Mở thư mục clip; không nhận đường dẫn từ client |
| GET | `/api/video_feed` | MJPEG |
| WS | `/ws/telemetry` | Số liệu 10 lần mỗi giây và sự kiện tức thời |

Gói telemetry: `type, t, fps, latency_ms, device, persons, score, state, mode, mode_seconds_left, solo, source{status, label}, zones[{id, state, dwell}], hints[]`. Gói sự kiện: `type, event{…}`. Client gửi lên `{audio_ready: true hoặc false}` mỗi 2 giây.

### 11.2 Quy tắc

- Lệnh thay đổi trạng thái phải có `Origin` trùng địa chỉ ứng dụng và `Content-Type: application/json`, nếu không trả 403. WebSocket kiểm `Origin` trước khi chấp nhận.
- `id` sự kiện khớp mẫu cố định và có trong nhật ký thì mới mở file.
- MJPEG: nén JPEG một lần cho mọi người xem, chỉ nén khi có người xem, tối đa 3 người. Generator dừng khi client ngắt hoặc ứng dụng tắt. Đặt `timeout_graceful_shutdown=3`, vì luồng MJPEG vô tận sẽ giữ Ctrl+C treo mãi.
- Ctrl+C dừng sạch trong 5 giây: đóng camera, ghi nốt clip dở.

---

## 12. Giao diện

Nền tối kiểu trung tâm giám sát, HTML, CSS và JavaScript thuần, không CDN, không font ngoài.

**Bố cục.** Từ 1100 px trở lên: đầu trang (tên, trạng thái nguồn, chế độ ẩn danh, thiết bị, FPS), video lớn bên trái, cột điều khiển 360 px bên phải, khay nhật ký dưới cùng. Hẹp hơn thì xếp dọc.

**Dưới video.** Thanh nút phát video và thanh nút vẽ vùng cấm (không đặt đè lên hình, vì che phần sàn cần vẽ), rồi thanh Violence Score 0–100% có vạch ngưỡng và chữ trạng thái (không chỉ dựa vào màu), kèm biểu đồ sóng 60 giây gần nhất.

**Cột điều khiển.**
1. *Nguồn hình:* ba thẻ Wi-Fi, USB, Video; nút Tìm điện thoại (chỉ dò dải /24 của mạng nội bộ, cổng 8080 và 4747, chỉ khi bấm); nhớ địa chỉ gần nhất, không nhớ địa chỉ có mật khẩu hay tham số; xoay, lật; Kết nối hoặc Dừng.
2. *Riêng tư:* nút gạt ba chế độ, đếm ngược khi đang căn góc.
3. *Vùng cấm:* Vẽ, danh sách vùng, Xoá, thanh trượt thời gian lảng vảng 0.5–10 giây.
4. *Báo động:* Test 1 người; Độ nhạy vung tay/đá 50–200%; Khoảng cách áp sát 60–160%; Ngưỡng 50–95%; Bật/tắt còi; Thử còi; Khôi phục mặc định.

**Khay nhật ký.** Giờ, loại (Ẩu đả hoặc Xâm nhập vùng cấm), điểm cao nhất, độ dài, nhãn TEST. Bấm để phát lại ngay trong trang. Ghim, Báo nhầm (chỉ ẩu đả), Xoá (có hỏi lại), "Mở thư mục lưu clip". Đủ 3 lần báo nhầm vượt ngưỡng đang đặt thì gợi ý mức thấp nhất bỏ được hai phần ba số lần đó, kèm số cảnh báo khác sẽ mất. Không tự đổi ngưỡng.

**Còi.** Tạo bằng Web Audio. Trình duyệt chặn âm thanh cho tới khi người dùng bấm vào trang, nên lần mở đầu có lớp phủ với nút "Bắt đầu giám sát" để mở khoá âm thanh. `AudioContext.state` khác `running` thì hiện dải cảnh báo "Còi đang bị chặn, bấm để bật". Không có tab nào báo `audio_ready` trong 5 giây thì máy chủ tự hú bằng `winsound`.

**Trạng thái phải có câu chữ riêng.** Chưa có nguồn (hướng dẫn 3 bước), đang nạp mô hình, đang kết nối, mất tín hiệu và đang nối lại, hết video, lỗi kèm cách sửa. Gợi ý theo số liệu: FPS dưới 12, người quá nhỏ, không thấy hông, khớp tay mờ quá nửa.

**Kỹ thuật.** Đưa dữ liệu vào trang bằng `textContent`. Mất WebSocket thì tự nối lại; ảnh MJPEG đứng thì nạp lại. Dùng được bằng bàn phím, tương phản chữ từ 4.5:1.

---

## 13. Cài đặt và chạy 1-click

**`setup.bat`** (chữ trong file không dấu, mở đầu bằng `chcp 65001` và `cd /d "%~dp0"`, mọi đường dẫn đặt trong ngoặc kép):
1. Tìm Python 64-bit 3.11–3.13 theo thứ tự `py -3.12`, `py -3.13`, `py -3.11`, `python`. Chạy thử một lệnh thật để loại bản giả của Microsoft Store.
2. Cảnh báo nếu đường dẫn dự án dài hơn 110 ký tự. PyTorch có file sâu 143 ký tự và Windows giới hạn 260 [đo].
3. Tạo `.venv`. Chạy lại `setup.bat` thì dùng tiếp bản có sẵn.
4. Cài torch **trước** mọi gói khác, nếu không pip kéo bản CPU theo Ultralytics. Có `nvidia-smi` thì thử lần lượt `cu128`, `cu126`; mỗi lần cài xong chạy `check_env.py --gpu` (phép conv thật), hỏng thì thử bản kế. Cuối cùng là `cpu`. Index: `https://download.pytorch.org/whl/<cu128|cu126|cpu>`.
   RTX 50 cần `cu128`; GTX 9 và 10 cần `cu126`. Không cài bản PyTorch mới hơn 2.11, vì từ 2.12 không còn gói `cu128`.
5. Cài `requirements.txt`, tải hai mô hình, đối chiếu SHA-256.
6. Chạy `check_env.py` đầy đủ, in bảng ĐẠT hoặc HỎNG kèm cách sửa.

**`run.bat`**: chưa có `.venv` thì nhắc chạy `setup.bat`. Có thì chạy `python -m app.main`. Ứng dụng mở ở `http://127.0.0.1:8000`; cổng bận bởi chính nó thì chỉ mở trình duyệt; bận bởi chương trình khác thì thử tới 8010. Trình duyệt chỉ mở **sau khi** cổng đã nghe; mô hình nạp ngầm trong lúc trang hiện "Đang nạp mô hình". Trong lúc giám sát, giữ máy không ngủ bằng `SetThreadExecutionState`, dừng thì trả lại.

Cách chạy `.bat`, `.venv` và nạp `.pt` trong thư mục có dấu tiếng Việt đã thử được [đo].

**`HUONG_DAN_NHANH.md`** gồm: cài và chạy; nối IP Webcam và DroidCam (đặt mật khẩu trong app **trước khi** bấm Start, 1280×720, 20–30 fps, khoá xoay màn hình, cắm sạc); nối bằng cáp; đặt camera (cao 2–2.5 m, chúc nhẹ xuống, thấy cả người, cách 3–6 m, đủ sáng, và **nhìn ngang lối đi chứ không nhìn dọc**: ở hành lang, người ta đứng đối mặt nhau theo chiều dọc lối đi, nhìn dọc thì gần như không bắt được đòn); căn góc rồi trả về nền đen; kịch bản test 5 phút; bảng xử lý sự cố; giới hạn và riêng tư ở Mục 3 và 17.

Kịch bản test 5 phút: đứng cách 2–4 m, đứng nghiêng để đấm sang ngang màn hình chứ không đấm vào ống kính; bật Test 1 người rồi đấm gió mạnh 3–4 cái; tắt Test 1 người và đấm lại để thấy điểm đứng yên; vẽ vùng cấm rồi bước chân vào; mở lại hai clip và xác nhận chỉ có khung xương trên nền đen.

---

## 14. Giao diện cho mô hình học sâu

- Lớp trừu tượng `ViolenceAnomalyAnalyzer`: `name`, `reset()`, `update(packet: SkeletonPacket) -> AnalyzerOutput`. Công thức Mục 7 là bản cài đặt mặc định `kinetic`.
- `SkeletonWindow` gom chuỗi thành tensor float32 `(C=3, T, V=17, M)`: C là x, y, độ tin cậy; lấy mẫu lại 15 Hz; T = 48; M = 2 người của cặp; toạ độ trừ tâm cặp và chia `L_AB`. Đây là dạng đầu vào của ST-GCN; PoseConv3D dựng heatmap từ cùng tensor.
- Plugin học sâu chạy ở luồng riêng, 2 lần mỗi giây. Điểm cuối là `max(kinetic, trọng số × học sâu)`. Plugin lỗi hoặc quá 300 ms ba lần liên tiếp thì tự tắt, ứng dụng chạy tiếp bằng `kinetic`.
- Mô hình học từ video thật `FightNet` (`analyzers/fightnet.py`, thêm 12/2026) không đi qua đường plugin mà ghép thẳng với công thức trong `AnalyzerHub._agree`: AI từ 75 thì tự báo được; công thức chỉ tính đủ điểm khi trong 2 giây gần đây AI nghi từ 60, nếu không thì còn một nửa. Đầu vào là 30 khung ở 15 Hz của một cặp người, chấm 4 lần mỗi giây. Chế độ Test 1 người chỉ dùng công thức. Thiếu hoặc hỏng `models/fightnet.pt`, hoặc tắt `violence.learned`, thì chạy bằng công thức.
- Học lại bằng `tools/train_fight.py`. Luôn chia tập theo cảnh gốc. Chỉ thay mô hình khi bản mới đo tốt hơn bản cũ trên cùng tập.

---

## 15. Nghiệm thu

| # | Tiêu chí | Cách kiểm |
|---|---|---|
| A1 | Clip không chứa ảnh gốc | Cho nguồn là nhiễu màu ngẫu nhiên, thay mô hình pose bằng khung xương giả của `synth.py` để có báo động, chạy cả 3 chế độ, giải mã clip: mọi pixel ngoài nét vẽ (nới 6 px) ≤ 24/255 |
| A2 | Không có file lạ | So danh sách file trong dự án và `%TEMP%` trước và sau 5 phút chạy có báo động |
| A3 | Bức tường pixel còn nguyên | Test phân tích import: các module sau tường không import `capture`, `pose`, `privacy`; nhét ảnh vào `SkeletonPacket` thì `TypeError` |
| A4 | Chấm điểm | Phụ lục A, hạt giống mới, ít nhất 2 chuỗi cho mỗi tổ hợp cảnh × góc × fps × α. Góc tới 45°: bắt đúng ≥ 93%; góc 60°: ≥ 60%; góc 75° và 90° chỉ báo cáo. Báo nhầm ≤ 2% tính chung mọi góc. Solo theo bảng 7.10, lệch không quá 10 điểm phần trăm |
| A5 | Rớt mạng | Máy chủ MJPEG giả ngừng gửi: báo mất tín hiệu trong 4 giây, có hình lại trong 3 giây sau khi máy chủ sống lại |
| A6 | Tốc độ | GPU ≥ 25 fps ở 720p, từ lúc lấy khung tới WebSocket p95 ≤ 120 ms; CPU ≥ 12 fps |
| A7 | Clip | FPS vào dao động 8–30 thì clip vẫn dài đúng ±0.2 giây; H.264 `yuv420p`; thẻ `<video>` phát và tua được |
| A8 | Không hở bằng chứng | Báo động liên tục 45 giây: cuối clip trước trùng đầu clip sau ±0.2 giây |
| A9 | Chặn truy cập lạ | `Origin` hoặc `Host` lạ bị 403; WebSocket lạ bị đóng; `id` kiểu `../` bị 404; chỉ nghe trên 127.0.0.1 |
| A10 | Không gọi mạng ngoài | Liệt kê kết nối của tiến trình trong 2 phút: chỉ có loopback và IP camera |
| A11 | Vùng cấm | Sai số thời gian ≤ 0.2 giây; đổi ID giữa chừng không xoá bộ đếm; hông trong chân ngoài thì không báo |
| A12 | Chạy lâu | 30 phút: RAM tăng ≤ 5%, số luồng không tăng, Ctrl+C dừng trong 5 giây |
| A13 | Giao diện | Mở bằng trình duyệt thật, đi hết các nút, không lỗi console, vẽ vùng đúng vị trí ở 2 cỡ cửa sổ |
| A14 | Video thật | Có clip người dùng cung cấp thì chạy `tools/evaluate.py <thư mục fight> <thư mục normal>`, in bảng đúng, nhầm và trễ. Chưa có thì ghi rõ "chưa đo" |
| A15 | Các bất biến còn lại | Sau mỗi khung, buffer gốc toàn số 0 (B5); khởi động lại và đổi nguồn đều về nền đen, tắt Solo (B6); ép `privacy.py` ném lỗi thì MJPEG phát khung đen (B7); mật khẩu camera giả không xuất hiện trong log, API, WebSocket, `config/` (B12) |

---

## 16. Thứ tự làm

| Phase | Nội dung | Xong khi |
|---|---|---|
| P0 | Khung dự án, `setup.bat`, `run.bat`, `check_env.py`, cấu hình | `setup.bat` chạy sạch, `check_env.py` đạt hết |
| P1 | types, filters, identity, analyzers, zones, `tests/synth.py` | A4, A11 và phần kiểu dữ liệu của A3 |
| P2 | render, recorder, events | A7, A8 |
| P3 | capture, pose, pipeline | A5, A6 |
| P4 | privacy | A1, A3, phần B5 và B7 của A15 |
| P5 | server, web, alarm | A9, A10, A13, A15 |
| P6 | Ghép toàn bộ, tài liệu, chạy lâu | A2, A12, bàn giao cho người dùng test 5 phút |

Trước khi tải PyTorch (khoảng 2.8 GB) và mô hình ở P0, báo dung lượng và nguồn cho người dùng.

---

## 17. Giới hạn phải ghi trong tài liệu

- **Hướng đánh quyết định khả năng phát hiện.** Lệch tới 45° so với mặt phẳng ảnh thì bắt tốt, lệch 60° còn khoảng 72%, từ 75° trở lên chỉ còn 11–23% [mô phỏng]. Cú đấm hướng vào ống kính gần như không tạo chuyển động trên ảnh, nên một camera nhìn khung xương 2D không bù được. Cách khắc phục là chọn chỗ đặt camera (Mục 13). Muốn phủ mọi hướng thì cần camera thứ hai đặt vuông góc, ngoài phạm vi bản này.
- Nhảy mạnh không theo nhịp nhau khi đứng sát, đùa giỡn, tập võ đối kháng có thể báo nhầm (17% ở cảnh N15 [mô phỏng]).
- Tối, xa, bị che, đông người thì giảm độ nhạy. Không phát hiện vũ khí.
- Clip khung xương cho thấy có hành vi, không cho biết là ai. Muốn có giá trị xác minh danh tính thì cần nguồn khác.
- Công cụ hỗ trợ, không thay người trực. Có nguy hiểm thì gọi 113.
- **Pháp lý (Việt Nam).** Điều 32 Luật Bảo vệ dữ liệu cá nhân 91/2025/QH15 yêu cầu báo cho người bị ghi hình ở nơi công cộng biết, và chỉ lưu trong thời gian cần thiết rồi xoá. Tài liệu nhắc dán biển báo camera. Đây là ghi chú, không phải tư vấn pháp lý.
- **Giấy phép.** Ultralytics dùng AGPL-3.0. Phân phối hoặc kinh doanh phần mềm đóng mã thì cần giấy phép thương mại của họ.

---

## Phụ lục A. Bộ cảnh tổng hợp cho `tests/synth.py`

**Cơ thể** (đơn vị L): bắp tay 0.646, cẳng tay 0.507, đùi 0.850, cẳng chân 0.854, đầu cách vai 0.42, nửa rộng vai 0.45, nửa rộng hông 0.30. Sinh chuyển động ở 240 Hz với đường cong giật tối thiểu `10u³ − 15u⁴ + 6u⁵`, khuỷu và gối giải bằng động học ngược hai đoạn. Toạ độ tay tính từ vai, x hướng về phía trước mặt, y hướng xuống.

**Cú đấm:** tay thủ ở (0.36; −0.12) và (0.24; −0.02). Một nửa là đấm thẳng (0.16–0.25 s), một nửa là vung ngang (lấy đà ra sau 0.18 s, thời gian vung × 1.35). Vai xoay tới 0.30 L. Nhắm đầu 60%, ngực 40%. Thu tay 0.20–0.34 s, nghỉ 0.35–0.80 s. 80% trúng: nạn nhân ngả 0.12–0.32 rad trong 0.12 s, hông dạt 0–0.12 L.
**Cú đá:** 0.22–0.32 s, thu 0.30–0.42 s, hông đẩy tới 0.25 L, nghỉ 0.60–1.00 s.

**Camera:** `x_ảnh = x·cos φ + z·sin φ`, `y_ảnh = y·cos α − (x·sin φ − z·cos φ)·sin α`. φ là góc lệch khỏi mặt phẳng ảnh, α là góc chúc xuống (0° và 30°). `z` là độ lệch bên của khớp: tay và vai ±0.45, chân và hông ±0.30, đổi dấu cho người thứ hai, bằng 0 khi φ = 0.

**Quan sát:** fps 10, 15, 30 với Δt lệch chuẩn 12%; nhoè bằng trung bình vị trí trong 1/30 s; nhiễu `σ = (0.02 + 0.004·b·v)` L; độ tin cậy `0.92 − 0.03·b·v ± 0.04`; khớp rớt với xác suất `kẹp((b·v − 7)/22)`, tối đa 0.6, khi đó độ tin cậy còn 0.02–0.25 và lệch thêm 0.25 L; lật trái/phải hai tay ở 1.5% số khung. `b = 1`, cảnh thiếu sáng `b = 2.2`. Mỗi chuỗi 8 giây, ẩu đả bắt đầu ở giây 2.

Bốn số trong mỗi ô là kết quả ở góc 0° / 45° / 60° / 90°, mỗi số tính trên 12 chuỗi.

| Mã | Cảnh thường (điểm phải dưới 75) | Gốc báo nhầm % | v2 báo nhầm % |
|---|---|---|---|
| N01 | Vẫy một tay cách 4 L: ±0.45 L, 1.6–2.4 Hz | 0/0/0/0 | 0/0/0/0 |
| N02 | Vẫy một tay cách 1.6 L | 0/0/0/0 | 0/0/0/0 |
| N03 | Tiến lại ôm nhau rồi vỗ lưng ±0.1 L, 1.8–2.6 Hz | 0/0/0/0 | 0/0/0/0 |
| N04 | Đi lướt qua nhau, mỗi người 2.3–3.2 L/s | 58/50/8/0 | 0/0/0/0 |
| N05 | Chạy lướt qua người đứng, 5.5–7 L/s | 58/100/67/33 | 0/0/0/0 |
| N06 | Nói chuyện khoa tay cách 1.3–1.7 L, ±0.25 L, 0.6–1.2 Hz | 0/0/0/0 | 0/0/0/0 |
| N07 | Bắt tay cách 1.7 L, lắc ±0.1 L, 2.5 Hz | 0/0/0/0 | 0/0/0/0 |
| N08 | Đập tay ba lần cách 1.9 L, đưa tay 0.3 s | 0/0/0/0 | 0/0/0/0 |
| N09 | Bật nhảy dang tay đồng bộ cách 2.2 L, 0.9–1.2 Hz | 0/8/17/8 | 0/0/0/0 |
| N10 | Khiêu vũ sát 1.2 L, 1.0–1.5 Hz, hông ±0.2 L | 0/0/0/0 | 0/0/0/0 |
| N11 | Khác độ sâu (cỡ 2:1), một người đấm gió | 0/0/0/0 | 0/0/0/0 |
| N12 | Đi chéo nhau, tracker tráo ID | 8/75/42/0 | 0/0/0/0 |
| N13 | Rung điện thoại 0.18 L ở 3 Hz | 0/0/0/0 | 0/0/0/0 |
| N14 | Một người đấm gió, tắt Solo | 0/0/0/0 | 0/0/0/0 |
| N15 | Nhảy mạnh, không theo nhịp nhau, cách 1.7 L, tay ±0.5 L, 1.0–1.8 Hz | 50/58/17/17 | 17/17/8/8 |
| N16 | Vỗ vai ba lần cách 1.4 L, 0.28–0.40 s | 0/0/0/0 | 0/0/0/0 |
| N17 | Ôm nhau nhảy mừng, 0.22 L, 1.1 Hz | 0/0/0/0 | 0/0/0/0 |
| N18 | Đi sánh vai cách 0.9 L, 2.6 L/s | 100/50/50/0 | 0/0/0/0 |
| N19 | Đưa đồ nhanh 0.35 s, cách 1.9 L | 0/0/0/0 | 0/0/0/0 |
| N20 | Ngồi xuống cạnh người khác cách 1.3 L, 0.7 s | 0/0/0/0 | 0/0/0/0 |
| N21 | Một người bật nhảy dang tay, người kia đứng yên cách 2.0 L | 0/8/8/0 | 0/0/0/0 |
| N22 | Giơ từng tay sang ngang, đồng bộ, cách 2.0 L, 0.6–0.9 Hz | 8/0/8/8 | 0/0/8/0 |
| N23 | Bật nhảy dang tay khác nhịp (0.85–1.0 và 1.05–1.25 Hz), cách 2.2 L | 0/100/100/100 | 0/0/0/0 |

| Mã | Cảnh ẩu đả (điểm phải đạt 75) | Gốc bắt % | v2 bắt % |
|---|---|---|---|
| F01 | Đấm nhau cách 1.8 L | 0/0/0/0 | 100/100/92/8 |
| F02 | Đấm nhau cách 2.15 L | 0/0/0/0 | 100/100/92/0 |
| F03 | Đánh một phía cách 1.3 L, nghỉ 0.2–0.5 s giữa hai đòn | 0/0/0/0 | 100/92/42/0 |
| F04 | Đá nhau cách 2.35 L | 0/0/0/0 | 100/100/100/42 |
| F05 | Vật lộn 0.75 L, mất dấu một người từ giây 3 tới giây 5 | 100/100/67/50 | 92/92/75/33 |
| F06 | Vật lộn 0.75 L: hông rung ±0.16 L ở 0.5–1.6 Hz, tay ±0.24 L ở 1.0–2.6 Hz | 100/92/75/42 | 100/100/75/8 |
| F07 | Một cú đấm rồi ngã gục trong 0.7 s | 0/0/0/0 | 83/83/33/0 |
| F08 | Như F01, thiếu sáng | 0/0/0/0 | 100/100/92/0 |
| F09 | Đấm nhau cách 1.6 L, tráo ID 4 lần, mất dấu 0.3 s | 42/50/50/0 | 100/100/75/0 |
| F10 | Cầm gậy hai tay bổ xuống đầu cách 1.5 L: giơ 0.4 s, bổ 0.18–0.26 s, nghỉ 0.5–0.9 s | 0/0/0/0 | 100/92/17/0 |
| F11 | Cả hai vung tay loạn xạ từ trên xuống cách 1.7 L: bổ 0.17–0.27 s, nghỉ 0.15–0.45 s | 0/0/0/0 | 92/100/100/25 |

---

## Phụ lục B. Cấu hình mặc định (`config/settings.json`)

```json
{
  "violence": { "threshold_pct": 75, "speed_sensitivity_pct": 100, "proximity_pct": 100, "cooldown_s": 12 },
  "zone": { "dwell_s": 2.0, "grace_s": 0.7, "rearm_s": 2.0 },
  "clip": { "pre_s": 5, "post_s": 5, "max_s": 30, "fps": 25, "crf": 14, "keep_days": 30, "max_gb": 2 },
  "model": { "weights": "yolo11s-pose.pt", "cpu_fallback": "yolo11n-pose.pt", "imgsz_gpu": 640, "imgsz_cpu": 480, "conf": 0.10, "iou": 0.70, "max_det": 20 },
  "ui": { "siren": true, "pc_siren_fallback": true, "sharpen": true, "sharpen_pct": 50, "last_url": "",
          "align_timeout_s": 180, "solo_timeout_s": 600 },
  "server": { "port": 8000 }
}
```

---

**Nhắc lại bốn điều quan trọng nhất:** ảnh gốc không bao giờ vượt qua bức tường pixel; bộ đệm và clip chỉ sinh ra từ số; công thức Mục 7 phải đạt mốc A4 trước khi ghép giao diện; chưa chạy thật thì không báo là xong.
