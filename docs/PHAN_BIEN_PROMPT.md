# Phản biện prompt gốc

Ngày 2026-12-24. Bản đã nâng cấp nằm ở [MASTER_PROMPT.md](MASTER_PROMPT.md).

## Kết luận nhanh

Prompt gốc có khung tốt: quy trình hai bước rõ ràng, bất biến "không bao giờ lưu ảnh gốc" đúng hướng, giao diện mô tả cụ thể. Nhưng nếu viết mã y nguyên thì gặp ngay bốn vấn đề:

1. **Công thức bỏ sót gần hết cảnh đấm, đá**, trong khi báo nhầm người đi sánh vai.
2. **Rớt Wi-Fi là đứng hình 30 giây**, không phải nối lại sau 2 giây.
3. **Bài test 1 người dễ thất bại**: ai cũng đấm thẳng vào camera, mà đòn đó không báo động lần nào khi mô phỏng.
4. **Ảnh gốc còn nhiều đường rò** mà câu "không lưu ảnh gốc" chưa chặn.

Các con số dưới đây có hai loại. **Đo** là chạy thật trên máy này. **Mô phỏng** là thử công thức trên khung xương do máy sinh ra, chưa phải video thật.

---

## 1. Nhận diện ẩu đả

| # | Lỗ hổng trong prompt gốc | Bằng chứng | Cách sửa (Master Prompt) |
|---|---|---|---|
| 1 | Đòi động năng vượt ngưỡng **liên tục 0.5 giây**. Một cú đấm chỉ kéo dài khoảng 0.2 giây | Mô phỏng: bắt được 0% ở cả bốn cảnh đấm nhau, đá nhau | Tích luỹ đủ 0.5 giây bằng chứng trong 1.5 giây gần nhất (7.8) |
| 2 | Hãm điểm khi hai hông cách nhau trên 2.2 L | Tính theo tỉ lệ cơ thể: tay đấm tới khoảng 2.1 L, chân đá tới khoảng 2.5 L | Đo khe hở từ **nắm đấm, bàn chân tới người kia**, không đo giữa hai hông (7.4) |
| 3 | Dùng vận tốc tuyệt đối nên người đi, chạy, hoặc rung điện thoại cũng có điểm | Mô phỏng, góc tới 60°: đi sánh vai báo nhầm 50–100%, chạy lướt qua 58–100% | Trừ chuyển động của thân, chỉ tính tay chân so với thân (7.2) |
| 4 | **Tập thể dục cạnh nhau** nhìn chéo thì trên ảnh tay quét vào người bên cạnh | Mô phỏng: bản nâng cấp đầu tiên của mình cũng báo nhầm 100% cảnh này | Hai bộ lọc: hai tay đối xứng, hai người đồng bộ. Sau khi thêm còn 0% ở góc 45°; góc 60° còn một cảnh báo nhầm 8% (7.5) |
| 5 | **Che khuất làm nhảy ID**: thư viện xoá bớt một trong hai người ôm vật nhau, tracker tráo ID | Đọc mã Ultralytics: ngưỡng gộp mặc định 0.5, bộ đệm tracker đếm theo khung chứ không theo giây | Ngưỡng 0.7, lớp giữ ID bằng hình học, và "bóng ma" giữ người bị che thêm 2 giây (6.1–6.3) |
| 6 | Không nói gì về ca không thấy hông (người ngồi trước bàn) | Mô phỏng: gõ phím ở chế độ Test bị chấm khoảng 60 điểm | Suy chiều dài thân từ vai và mũi (7.1) |
| 7 | Đưa gia tốc và IoU vào điểm | Ở 10–15 khung/giây một cú đấm chỉ có 2–3 mẫu nên gia tốc chủ yếu là nhiễu. IoU cao cả khi ôm nhau | Vẫn tính gia tốc cho plugin, nhưng không chấm điểm (7.3, 7.6) |

**So sánh công thức trước và sau** (mô phỏng, 1.896 chuỗi mới, 23 cảnh thường và 11 cảnh đánh nhau):

| Hướng đánh lệch khỏi mặt phẳng ảnh | 0° | 45° | 60° | 75° | 90° (dọc ống kính) |
|---|---|---|---|---|---|
| Bản mới: bắt đúng | 97% | 96% | 72% | 23% | 11% |
| Bản mới: báo nhầm | 0.7% | 0.7% | 0.7% | | 0.4% |
| Prompt gốc: bắt đúng | 22% | 22% | 17% | 11% | 8% |
| Prompt gốc: báo nhầm | 12% | 20% | 14% | | 7% |

Prompt gốc không cho con số ngưỡng động năng, nên mình hiểu công thức theo nghĩa đen và lấy mức tốt nhất trong 6 mức đã quét.

---

## 2. Riêng tư

| # | Lỗ hổng | Bằng chứng | Cách sửa |
|---|---|---|---|
| 1 | Ring buffer chứa **khung hình** nền đen. Ảnh gốc và ảnh sạch cùng kiểu dữ liệu, nên một dòng mã truyền nhầm biến là lộ mặt vào clip | Phân tích thiết kế | Bộ đệm chỉ chứa **toạ độ số**, clip vẽ lại từ số. Phần ghi clip không bao giờ cầm ảnh. RAM giảm từ khoảng 830 MB còn vài MB (B1, B2) |
| 2 | Chọn file video qua trình duyệt là upload, tạo **bản sao video gốc trong `%TEMP%`** | Cách FastAPI xử lý file lớn | Mở file tại chỗ bằng hộp thoại Windows (B4) |
| 3 | "Che khuôn mặt" theo kiểu thấy mặt thì che: AI bỏ sót ai thì lộ mặt người đó | Phân tích thiết kế | Đảo lại: mặc định mờ hết, chỉ trả nét phần thân dưới cổ của người đã nhận ra (Mục 9) |
| 4 | Làm mờ Gaussian cố định vẫn nhận ra mặt khi người đứng gần | Phân tích thiết kế | Thu ảnh xuống lưới thô, đầu không quá 6 ô (Mục 9) |
| 5 | Thư viện YOLO mặc định **gửi thống kê sử dụng về Google Analytics** | Đọc mã Ultralytics 8.4.218 | Tắt trước khi nạp, có test liệt kê kết nối mạng (B9, A10) |
| 6 | Web chạy ở `127.0.0.1` nhưng trang web lạ đang mở vẫn gọi tới được | Nguyên lý trình duyệt | Kiểm `Host`, `Origin`, kể cả WebSocket (B8, A9) |
| 7 | "Ẩn danh tuyệt đối" là **nói quá**: khung xương vẫn đoán được giới tính khoảng 87%, nhận lại người khoảng 80% | Nghiên cứu arXiv 2111.15129 | Clip tự xoá sau 30 ngày, nói thật điều này trong tài liệu (Mục 3) |
| 8 | Luồng từ điện thoại sang máy tính là ảnh gốc chưa mã hoá trên Wi-Fi | Cách IP Webcam, DroidCam hoạt động | Hướng dẫn đặt mật khẩu trước khi bấm Start (Mục 13) |

Về luật: Điều 32 Luật 91/2025/QH15 (hiệu lực từ 1/1/2026) yêu cầu báo cho người bị ghi hình ở nơi công cộng biết và chỉ lưu trong thời gian cần thiết. Tài liệu sẽ nhắc dán biển báo.

---

## 3. Camera

| # | Lỗ hổng | Bằng chứng | Cách sửa |
|---|---|---|---|
| 1 | Nối lại mỗi 2 giây là bất khả thi nếu không đặt timeout | Đo: OpenCV treo đúng **30.0 giây** khi rớt mạng; đặt timeout còn 3.1 giây | Timeout 3 giây khi mở và khi đọc (5.3) |
| 2 | Ý tưởng chỉ giữ 1 khung mới nhất là đúng | Đo trên luồng giả: trễ 18 ms so với 473 ms khi đọc tuần tự | Giữ nguyên (5.5) |
| 3 | Áp dụng ý đó cho file video thì video chạy nhanh, bỏ khung; khi lặp lại thì báo động giả ở chỗ nối | Phân tích thiết kế | Đồng hồ riêng cho file, reset khi lặp (4.4) |
| 4 | Điện thoại dựng dọc cho hình nằm ngang, AI nhận người kém | Kinh nghiệm chung, chưa đo | Nút xoay và lật hình (5.8) |

---

## 4. Clip, codec và Windows

| # | Lỗ hổng | Bằng chứng | Cách sửa |
|---|---|---|---|
| 1 | Prompt gốc chọn `imageio-ffmpeg` là **đúng**, nhưng chưa cấm quay về `cv2.VideoWriter`. Codec `avc1` của OpenCV không mở được file trong thư mục có dấu tiếng Việt; `mp4v` ghi được nhưng trình duyệt không phát | Đo trên cả hai bản OpenCV 4.10 và 5.1, và trên Chromium 156 | Giữ `imageio-ffmpeg` và cấm `cv2.VideoWriter`: ghi và phát được, 10 giây video mã hoá trong 0.8 giây, dưới 0.5 MB (10.7) |
| 2 | Chữ "XÂM NHẬP" in ra thành dấu hỏi | Đo: `cv2.putText` | Vẽ chữ bằng Pillow (Mục 9) |
| 3 | FPS dao động 8–30 làm clip chạy nhanh hoặc chậm sai | Phân tích thiết kế | Nội suy về 25 fps theo thời gian thật (10.5) |
| 4 | Clip 10 giây cộng cooldown 12 giây: vụ đánh nhau dài bị **hở 2 giây** giữa hai clip | Tính tay | Clip tự kéo dài tới 30 giây, rồi nối clip kế tiếp (10.2) |
| 5 | Card RTX 5050 cần đúng bản PyTorch `cu128`, và từ PyTorch 2.12 không còn bản này | Kiểm danh sách gói tải, và bản 2.11 đã chạy được trên máy | Ghim 2.11, `setup.bat` chạy thử phép tính thật rồi mới chọn (Mục 13) |

---

## 5. Giao diện và vận hành

| # | Lỗ hổng | Cách sửa |
|---|---|---|
| 1 | Chrome chặn còi cho tới khi người dùng bấm vào trang, nên còi có thể câm mà không ai biết | Nút "Bắt đầu giám sát" mở khoá âm thanh, dải cảnh báo khi bị chặn, máy tự hú khi không có tab nào (Mục 12) |
| 2 | Vẽ vùng cấm trên nền đen thì không thấy phòng | Tạm chuyển sang chế độ căn góc khi vẽ (8.1) |
| 3 | Người thử sẽ đấm thẳng vào camera, mà đòn đó cho **0%** (mô phỏng) vì không tạo chuyển động trên ảnh | Hiện câu "Đứng nghiêng, đấm sang ngang màn hình" khi bật Test 1 người (7.10) |
| 4 | Quên tắt chế độ Test thì mọi cái vung tay đều báo động | Nhãn vàng cố định, tự tắt sau 10 phút (7.10) |
| 5 | Kiểm cổ chân **hoặc** hông: người đứng phía trước vùng cấm bị báo oan | Ưu tiên cổ chân, chỉ dùng hông khi không thấy chân (8.4) |

---

## 6. Những chỗ khác yêu cầu gốc, cần bạn đồng ý

| Prompt gốc | Bản nâng cấp | Bạn được, mất gì |
|---|---|---|
| Khoảng cách 1.8 / 2.2 L giữa hai hông | Khoảng cách từ nắm đấm, bàn chân tới người kia | Bắt được đòn tầm xa. Thanh trượt vẫn giữ |
| Vượt ngưỡng liên tục 0.5 giây | Đủ 0.5 giây bằng chứng trong 1.5 giây | Bắt được đấm đá. Trễ trung vị 1.2 giây |
| Ring buffer chứa khung hình nền đen | Ring buffer chứa toạ độ số, lúc lưu mới vẽ ra | Kín hơn, nhẹ RAM hơn. Clip nhìn vẫn vậy |
| Gia tốc và IoU góp vào điểm | Gia tốc vẫn tính cho plugin, IoU chỉ để biết hai người chồng nhau; cả hai không vào điểm | Bớt nhiễu |
| Clip đúng 10 giây | 10 tới 30 giây tuỳ vụ việc | Không hở bằng chứng, clip dài hơn |
| "Che khuôn mặt" thấy rõ phòng | Phòng bị vỡ ô, chỉ thân người rõ | An toàn hơn, hình xấu hơn |
| Chọn video trong trang web | Hộp thoại chọn file của Windows | Không có bản sao video gốc |
| Không nói thời hạn lưu | Tự xoá sau 30 ngày hoặc quá 2 GB, trừ clip bạn ghim | Hợp với quy định chỉ lưu trong thời gian cần thiết, đỡ đầy ổ. Clip quan trọng phải bấm ghim |
| "Làm mờ nền" bật bao lâu cũng được | Tự về nền đen sau 3 phút, gia hạn được | Không lo quên tắt |
| Test 1 người bật bao lâu cũng được | Tự tắt sau 10 phút | Không lo quên tắt, test lâu thì bật lại |

Mình giữ YOLO11s như bạn yêu cầu. YOLO26s mới hơn, độ chính xác công bố 62.9 so với 58.9 mAP, tốc độ trên máy này 9.6 so với 8.3 ms mỗi khung. Muốn đổi chỉ sửa một dòng cấu hình.

---

## 7. Giới hạn còn lại

- **Hướng đánh là điểm yếu lớn nhất.** Đánh dọc theo ống kính gần như không bắt được. Nếu hướng đánh ngẫu nhiên thì bắt khoảng 73% số vụ. Đặt camera nhìn ngang lối đi, đừng nhìn dọc hành lang. Muốn phủ hết phải có camera thứ hai vuông góc.
- Nhảy mạnh không theo nhịp nhau khi đứng sát, đùa giỡn, tập võ đối kháng có thể báo nhầm.
- Clip cho thấy có đánh nhau, không cho biết ai đánh ai.

**Chưa kiểm chứng:** độ chính xác trên video thật, camera điện thoại thật, mô hình pose với trọng số thật (mới đo tốc độ bằng trọng số ngẫu nhiên), và ba gói web mới nhất (`fastapi`, `uvicorn`, `websockets`).

---

## 8. Năm ca thử sau khi viết mã

1. **Bình thường:** hai người giả vờ đấm nhau, đứng ngang khung hình. Phải báo động trong khoảng 1–3 giây.
2. **Khó:** hai người tập thể dục dang tay cạnh nhau, camera nhìn chéo. Không được báo.
3. **Biên:** hai người ôm nhau, vỗ lưng, rồi tách ra vẫy tay. Không được báo.
4. **Hỏng hóc:** tắt Wi-Fi điện thoại 10 giây rồi bật lại. Hình phải tự về.
5. **Cố tình phá:** đang báo động thì gạt sang "Làm mờ nền", rồi mở clip vừa lưu. Clip vẫn chỉ có khung xương trên nền đen.

---

## 9. Nguồn

- [Ultralytics YOLO11](https://docs.ultralytics.com/models/yolo11/), [YOLO26](https://docs.ultralytics.com/models/yolo26/): độ chính xác và cách dùng mô hình pose.
- PyTorch: [ngừng CUDA 12.8 từ bản 2.12](https://dev-discuss.pytorch.org/t/introducing-cuda-13-2-and-deprecating-cuda-12-8-release-2-12/3337), [ngừng CUDA 12.6 từ bản 2.15](https://dev-discuss.pytorch.org/t/notice-cuda-12-6-wheels-will-no-longer-be-published-from-pytorch-2-15-drops-maxwell-pascal-volta/3432).
- [Ẩn danh hoá dữ liệu khung xương, arXiv 2111.15129](https://arxiv.org/abs/2111.15129).
- [RWF-2000, arXiv 1911.05913](https://arxiv.org/abs/1911.05913): bộ dữ liệu phải xin tác giả.
- [Quy định ghi âm, ghi hình nơi công cộng](https://xaydungchinhsach.chinhphu.vn/quy-dinh-bao-ve-du-lieu-ca-nhan-thu-duoc-tu-hoat-dong-ghi-am-ghi-hinh-tai-noi-cong-cong-119250730154729554.htm), Cổng thông tin Chính phủ.
- [Chính sách tự phát âm thanh của Chrome](https://developer.chrome.com/blog/autoplay).
- [IP Webcam: đường dẫn luồng video](https://www.ispyconnect.com/camera/ip-webcam-%28android%29).
