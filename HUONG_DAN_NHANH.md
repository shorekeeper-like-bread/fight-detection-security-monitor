# Hướng dẫn nhanh: Giám sát ẩn danh

Phần mềm nhìn camera điện thoại, chỉ vẽ khung xương trên nền đen, và báo động khi có xô xát hoặc có người bước vào vùng cấm. Mọi thứ chạy trên máy tính của bạn, không gửi gì lên mạng.

**Đây là công cụ hỗ trợ, không thay người trực. Có nguy hiểm thì gọi 113.**

## 1. Cài đặt (một lần)

Cần Windows 10 hoặc 11, Python 64-bit bản 3.11, 3.12 hoặc 3.13, khoảng 8 GB ổ đĩa trống và mạng để tải.

1. Bấm đúp **`setup.bat`**. Lần đầu tải khoảng 3 GB nếu máy có card NVIDIA.
2. Chờ tới dòng `=== XONG ===`. Có dòng `[HONG]` thì làm theo cách sửa ghi cạnh nó rồi chạy lại `setup.bat`.

Cài xong thì không cần Internet nữa.

## 2. Mở phần mềm

1. Bấm đúp **`run.bat`**. Trình duyệt tự mở trang `http://127.0.0.1:8000` (số cuối có thể là 8001 tới 8010 nếu cổng 8000 đang bận).
2. Bấm **Bắt đầu giám sát**. Phải bấm nút này thì trình duyệt mới cho còi kêu.
3. Muốn tắt hẳn: đóng cửa sổ đen có tên "Giam sat an danh".

Giữ cửa sổ đen mở trong lúc canh. Đóng trang web thì phần mềm vẫn canh, và máy tính tự hú còi thay trang web.

## 3. Nối camera điện thoại

### Cách A: Wi-Fi

Điện thoại và máy tính phải **chung một Wi-Fi**.

1. Cài **IP Webcam** (Android) hoặc **DroidCam** (Android, iPhone).
2. **Đặt tên đăng nhập và mật khẩu trong app trước khi bấm Start**, nếu app có mục này. Hình từ điện thoại sang máy tính là hình thật, chưa mã hoá. Không đặt mật khẩu thì ai chung Wi-Fi và biết địa chỉ cũng xem được. App không có mục mật khẩu thì chỉ dùng trên Wi-Fi nhà mình, hoặc nối cáp.
3. Chọn độ phân giải **1280×720**, tốc độ **20–30 khung/giây**. Khoá xoay màn hình và cắm sạc.
4. Bấm Start trong app rồi nhìn địa chỉ app hiện ra.
5. Trên trang giám sát, chọn thẻ **Wi-Fi**, bấm **Tìm điện thoại**, chờ vài giây rồi bấm vào tên hiện ra. Có mật khẩu thì gõ vào, sau đó bấm **Kết nối**.

Nút này dò các máy trong mạng nội bộ ở hai cổng 8080 và 4747, chỉ khi bạn bấm. Chỉ nên dùng ở mạng của bạn. Không tìm ra thì gõ địa chỉ app đang hiện:

| App | Địa chỉ mẫu |
|---|---|
| IP Webcam | `http://192.168.1.5:8080/video` |
| DroidCam | `http://192.168.1.5:4747/video` |

Thay `192.168.1.5` bằng dãy số app đang hiện. Phần mềm nhớ địa chỉ cho lần sau. Mật khẩu thì chỉ nằm trong bộ nhớ tạm, không lưu lại, nên lần sau phải gõ lại.

### Cách B: cáp USB

Dùng app biến điện thoại thành webcam, ví dụ DroidCam kèm bản cài trên máy tính. Chọn thẻ **USB**, bấm **Quét camera**, chọn camera rồi **Kết nối**. Cách này ít trễ và kín hơn Wi-Fi.

### Cách C: video có sẵn

Chọn thẻ **Video**, bấm **Chọn video**. Phần mềm đọc file tại chỗ, không sao chép.

## 4. Đặt camera (ảnh hưởng nhiều nhất tới kết quả)

- **Nhìn ngang lối đi, đừng nhìn dọc.** Trong hành lang, hai người thường đứng đối mặt theo chiều dọc. Camera đặt ở cuối hành lang gần như không bắt được đòn đánh.
- Cao 2–2,5 m, chúc nhẹ xuống.
- Thấy trọn người từ đầu tới chân, cách 3–6 m.
- Đủ sáng, không ngược sáng, gắn chắc để không rung.

Căn góc: bấm **Làm mờ nền** để thấy khung cảnh, chỉnh camera, rồi bấm **Ẩn danh tuyệt đối**. Quên thì sau 3 phút phần mềm tự về nền đen. 

**Người trong hình phải đứng thẳng.** Hình nằm ngang thì phần mềm tự xoay sau khoảng 2 giây thấy người, lộn ngược thì khoảng 4 tới 8 giây, và báo ngay dưới hình. Nếu nó xoay sai (ví dụ lúc mở camera chỉ có người đang nằm), bấm **Xoay 90°** tới khi thẳng; từ đó phần mềm không tự xoay camera này nữa cho tới khi bạn tắt phần mềm. Hình lộn ngược thì phải tự bấm Xoay hai lần, vì lúc đó phần mềm không nhận ra ai.

## 5. Thử trong 5 phút

1. Đứng cách camera 2–4 m, **đứng nghiêng để cú đấm đi sang ngang màn hình**. Đấm thẳng vào ống kính sẽ không lên điểm.
2. Bấm **Test 1 người**, đấm gió mạnh 3–4 cái. Điểm vượt ngưỡng, còi kêu, nhật ký có dòng ghi "TEST".
3. Tắt Test 1 người, đấm lại y như vậy. Điểm phải đứng yên, vì bình thường phần mềm chỉ báo khi có hai người.
4. Bấm **Vẽ vùng cấm**, bấm chuột vào các góc trên hình, bấm **Xong**. Bước chân vào vùng và ở đó hơn 2 giây: phải có báo động. (Chuột phải để bỏ đỉnh cuối, Esc để huỷ.)
5. Trong nhật ký, bấm **Xem** ở cả hai dòng. Clip chỉ được có khung xương trên nền đen.

Test 1 người tự tắt sau 10 phút.

## 6. Dùng hằng ngày

- Mỗi báo động có một clip: 5 giây trước, đoạn xảy ra và 5 giây sau. Bấm **Mở thư mục lưu clip** để lấy file.
- Clip tự xoá sau 30 ngày, hoặc khi cả thư mục quá 2 GB. Bấm **Ghim** để giữ lại.
- Gặp cảnh báo sai thì bấm **Báo nhầm** ở dòng đó, đừng xoá. Đủ 3 lần, phần mềm gợi ý ngưỡng mới và nói rõ sẽ mất bao nhiêu cảnh báo khác. Ngưỡng chỉ đổi khi bạn bấm đồng ý.
- Camera mất tín hiệu quá 10 giây, hoặc ống kính bị che hay phòng tối hẳn quá 5 giây, thì còi kêu ngắn và có dòng trong nhật ký. Lúc đó phần mềm **không canh được**, hãy ra xem camera. Dòng này không có clip. Tắt điện ban đêm mà camera không nhìn được trong tối thì cũng bị báo một lần.
- **AI học từ video** nên để bật: đo trên video thật thì bắt được nhiều hơn và ít nhầm cảnh ôm, đập tay hơn. Tắt đi thì phần mềm chấm bằng công thức như trước.
- Báo nhầm nhiều thì tăng **ngưỡng báo động**. Bỏ sót thì hạ ngưỡng. Chỉnh rối thì bấm **Khôi phục mặc định**.
- Hình camera hơi mờ thì chọn **Che khuôn mặt**, bật **Làm nét hình** và kéo **Mức làm nét**. Chỉ phần thân người rõ hơn; mặt và nền vẫn che, mờ như cũ. Hình rung hay lệch nét nặng thì chỉ đỡ một ít, nên lau ống kính và chỉnh nét trên điện thoại trước.
- Địa chỉ IP điện thoại đổi thì vùng cấm không tự theo. Bấm **Dùng lại vùng đã vẽ**.

## 7. Khi gặp sự cố

| Thấy gì | Làm gì |
|---|---|
| "Điện thoại từ chối kết nối" | Trong app camera chưa bấm Start, hoặc sai số cổng (8080 hay 4747) |
| "Không tới được điện thoại" | Hai máy khác Wi-Fi, hoặc Wi-Fi khách chặn. Đổi mạng hoặc dùng cáp |
| "Không tìm thấy địa chỉ này" | Gõ sai dãy số IP |
| Báo sai mật khẩu | Gõ lại đúng tên và mật khẩu đã đặt trong app |
| "Mất tín hiệu, đang nối lại" | Phần mềm tự nối lại. Kiểm pin, Wi-Fi, app camera có bị tắt không |
| "Camera có hình nhưng chưa thấy người nào" | Phòng trống thì bỏ qua. Có người thì mở nắp che ống kính, bật đèn, bấm **Làm mờ nền** xem camera quay về đâu |
| "Camera bị che hoặc quá tối" | Gỡ vật che, lau ống kính, bật thêm đèn |
| Không quét ra camera USB | Rút ra cắm lại, đóng Zoom, Teams, Camera |
| Báo dưới 12 khung/giây | Đóng chương trình nặng (game, máy ảo), giảm độ phân giải điện thoại, dùng cáp |
| Có báo động mà không có tiếng | Bấm vào trang một lần, bấm **Thử còi**, xem nút còi có đang ghi "Còi: tắt" và âm lượng Windows |
| Báo ẩu đả liên tục dù không có gì | Xem hình có đang nằm ngang không, bấm Xoay 90°. Hình đã thẳng thì tăng ngưỡng báo động |
| Không có khung xương | Người quá xa, tối, bị che, hoặc hình bị xoay hay lộn ngược mà phần mềm chưa tự xoay được (bấm Xoay 90°) |
| Cửa sổ đen báo lỗi rồi dừng | Xem dòng cuối trong `logs\app.log`, chạy lại `setup.bat` |

## 8. Phần mềm không làm được gì

- **Đánh nhau theo hướng thẳng vào ống kính gần như không bắt được.** Đo bằng khung xương mô phỏng: lệch tới 45° so với mặt phẳng hình thì bắt được trên 95%, lệch 60° khoảng 72–80%, từ 75° trở lên chỉ còn 11–28%. Muốn phủ mọi hướng cần thêm camera đặt vuông góc, bản này chưa hỗ trợ.
- **Vẫn bỏ sót nhiều vụ thật.** Đo trên 650 đoạn video ngắn có sẵn: camera an ninh thật bắt được khoảng 1/3 số vụ, báo nhầm khoảng 2 trên 100 đoạn bình thường. Video diễn trong phòng bắt được khoảng 7/10, báo nhầm khoảng 1/10, dù đoạn bình thường cố ý chọn cảnh dễ nhầm như ôm, đập tay. Nơi khác hẳn video đã học thì kém hơn.
- Chưa đo báo nhầm khi để chạy nhiều giờ với AI mới. Trước khi có AI, đám đông chen sát nhau trung bình khoảng 13 phút báo nhầm một lần. Hãy tự thử ở chỗ của bạn trước khi tin (mục 10).
- Nhảy mạnh sát nhau, đùa giỡn, tập võ có thể báo nhầm.
- Tối, xa, bị che, đông người thì kém nhạy. Người đánh nhau cứ khoảng 1 giây lại bị che một lần thì bắt được chừng 80% (mô phỏng).
- Không nhận ra dao, súng hay vũ khí.
- Clip cho biết có chuyện gì xảy ra, **không cho biết là ai**.

## 9. Riêng tư và pháp lý

- Ổ đĩa chỉ nhận clip khung xương và nhật ký. Phần mềm không ghi hình gốc, không ghi âm, không nhận dạng mặt.
- Hình gốc vẫn đi qua bộ nhớ tạm của máy khi xử lý. Windows có thể đẩy bộ nhớ này ra file tạm của hệ thống (pagefile, ngủ đông).
- **Khung xương không phải ẩn danh tuyệt đối.** Dáng đi có thể gợi ra người quen, và nghiên cứu cho thấy máy tính đoán lại được người từ dáng. Đừng giữ hay chia sẻ clip lâu hơn cần thiết.
- Chế độ **Làm mờ nền** và **Che khuôn mặt** chỉ để căn góc. Đông người thì có thể sót mặt.
- Theo Điều 32 Luật Bảo vệ dữ liệu cá nhân 91/2025/QH15, phải báo cho người bị ghi hình ở nơi công cộng biết, và chỉ lưu trong thời gian cần thiết. Hãy **dán biển báo có camera**. Đây là lời nhắc, không phải tư vấn pháp lý.
- Phần nhận dạng dáng người dùng Ultralytics YOLO, giấy phép AGPL-3.0. Muốn bán hoặc phân phối phần mềm mà không mở mã nguồn thì phải mua giấy phép thương mại của họ.

## 10. Đo thử trên video của bạn

Chuẩn bị hai thư mục: một thư mục video có xô xát, một thư mục sinh hoạt bình thường. Mở PowerShell tại thư mục phần mềm rồi chạy:

```powershell
.venv\Scripts\python.exe -X utf8 tools\evaluate.py "D:\video\xo_xat" "D:\video\binh_thuong"
```

Bảng in ra cho biết video nào bắt đúng, bỏ sót hay báo nhầm. Công cụ này không ghi hình. Thêm `--threshold 65` để thử ngưỡng khác, `--formula` để xem kết quả khi tắt AI học từ video.
