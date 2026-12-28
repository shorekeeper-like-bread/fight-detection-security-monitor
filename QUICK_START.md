# Quick start

The software watches a phone camera, draws people only as skeletons on a black background, and raises an alarm when it sees a fight or someone entering a restricted zone. Everything runs on your computer and nothing is sent to the Internet.

**This is an assistive tool, not a replacement for a guard. In danger, call the police (113 in Vietnam).**

The interface is in Vietnamese. Labels are written below as they appear on screen, with the English meaning in brackets.

## 1. Install (once)

You need Windows 10 or 11, 64-bit Python 3.11, 3.12 or 3.13, about 8 GB of free disk space and an Internet connection.

1. Double-click **`setup.bat`**. The first run downloads about 3 GB if the machine has an NVIDIA card.
2. Wait for the line `=== XONG ===` (Done). If a line starts with `[HONG]` (Failed), follow the fix written next to it and run `setup.bat` again.

After that, no Internet connection is needed.

## 2. Open the software

1. Double-click **`run.bat`**. The browser opens `http://127.0.0.1:8000`. The last number can be 8001 to 8010 when port 8000 is busy.
2. Press **Bắt đầu giám sát** (Start monitoring). The browser allows the siren only after you press it.
3. To stop completely, close the black window named "Giam sat an danh".

Keep the black window open while monitoring. If you close the web page, the software keeps watching and the computer sounds the siren instead.

## 3. Connect a phone camera

### Option A: Wi-Fi

The phone and the computer must be on **the same Wi-Fi**.

1. Install **IP Webcam** (Android) or **DroidCam** (Android, iPhone).
2. **Set a user name and password in the app before you press Start**, if the app allows it. The phone sends the real picture to the computer without encryption. Without a password, anyone on the same Wi-Fi who knows the address can watch. If the app has no password setting, use it only on your home Wi-Fi or connect a cable.
3. Choose **1280×720** at **20–30 frames per second**. Lock the screen rotation and plug in the charger.
4. Press Start in the app and note the address it shows.
5. On the monitoring page, open the **Wi-Fi** tab, press **Tìm điện thoại** (Find phone), wait a few seconds and choose the name that appears. Enter the password if there is one, then press **Kết nối** (Connect).

This button looks for devices on your local network on ports 8080 and 4747, and only when you press it. Use it only on your own network. If nothing is found, type the address shown in the app:

| App | Example address |
|---|---|
| IP Webcam | `http://192.168.1.5:8080/video` |
| DroidCam | `http://192.168.1.5:4747/video` |

Replace `192.168.1.5` with the number in your app. The address is remembered for next time. The password is kept only in memory, so you type it again after a restart.

### Option B: USB cable

Use an app that turns the phone into a webcam, such as DroidCam with its program on the computer. Open the **USB** tab, press **Quét camera** (Scan for cameras), choose one and press **Kết nối**. This has less delay and is more private than Wi-Fi.

### Option C: an existing video

Open the **Video** tab and press **Chọn video** (Choose video). The file is read where it is and not copied.

## 4. Place the camera (this affects the results most)

- **Look across the walkway, not along it.** In a corridor two people usually face each other along its length, so a camera at the end of the corridor catches almost no blows.
- 2–2.5 m high, tilted slightly down.
- Whole bodies visible from head to foot, 3–6 m away.
- Enough light, not against the light, and mounted firmly so that it does not shake.

To aim the camera, press **Làm mờ nền** (Blur the background) to see the scene, adjust it, then press **Ẩn danh tuyệt đối** (Fully anonymous). If you forget, the software returns to the black background after 3 minutes.

**People must be upright in the picture.** A sideways picture is rotated automatically about 2 seconds after someone is seen, and an upside-down one after about 4 to 8 seconds. A message under the picture tells you. If it rotates the wrong way, for example because the only person was lying down when the camera started, press **Xoay 90°** (Rotate 90°) until it is upright. The software then stops rotating this camera by itself until you close it. If nobody is recognised in an upside-down picture, press the button twice.

## 5. Test it in five minutes

1. Stand 2–4 m from the camera, **side-on, so that your punches move across the screen**. Punching straight at the lens does not raise the score.
2. Press **Test 1 người** (One-person test) and punch the air hard 3–4 times. The score passes the threshold, the siren sounds, and the log gets a line marked "TEST".
3. Turn the one-person test off and punch again in the same way. The score must stay still, because normally the software reports only when two people are present.
4. Press **Vẽ vùng cấm** (Draw a restricted zone), click the corners on the picture and press **Xong** (Done). Step into the zone and stay for more than 2 seconds: there must be an alarm. (Right-click removes the last corner, Esc cancels.)
5. In the log, press **Xem** (View) on both lines. The clips must show only skeletons on black.

The one-person test turns itself off after 10 minutes.

## 6. Daily use

- Each alarm has a clip: 5 seconds before, the event, and 5 seconds after. Press **Mở thư mục lưu clip** (Open the clip folder) to get the files.
- Clips are deleted after 30 days, or when the folder grows beyond 2 GB. Press **Ghim** (Pin) to keep one.
- For a false alarm, press **Báo nhầm** (False alarm) on that line instead of deleting it. After 3 of them the software suggests a new threshold and says how many other alarms it would lose. The threshold changes only if you agree.
- If the camera loses its signal for more than 10 seconds, or the lens is covered or the room is fully dark for more than 5 seconds, there is a short siren and a line in the log without a clip. The software **cannot watch** at that time, so check the camera. Turning off the lights at night also causes one such alert if the camera cannot see in the dark.
- Leave **AI học từ video** (AI trained on video) on. On real videos it caught more fights and confused fewer hugs and high-fives. When it is off, the software uses only the motion formula.
- If there are many false alarms, raise the **ngưỡng báo động** (alarm threshold). If it misses events, lower it. **Khôi phục mặc định** (Restore defaults) resets everything.
- If the picture is slightly blurred, choose **Che khuôn mặt** (Hide faces), turn on **Làm nét hình** (Sharpen) and move **Mức làm nét** (Sharpness). Only bodies become clearer. Faces and the background stay hidden. It helps little with heavy shake or bad focus, so clean the lens and focus the phone first.
- Restricted zones do not follow the phone when its IP address changes. Press **Dùng lại vùng đã vẽ** (Reuse the drawn zones).

## 7. Troubleshooting

| What you see | What to do |
|---|---|
| "Điện thoại từ chối kết nối" (The phone refused the connection) | Start was not pressed in the camera app, or the port is wrong (8080 or 4747) |
| "Không tới được điện thoại" (Cannot reach the phone) | The two devices are on different Wi-Fi networks, or a guest network blocks them. Change the network or use a cable |
| "Không tìm thấy địa chỉ này" (Address not found) | The IP address is mistyped |
| Wrong password | Type the exact name and password set in the app |
| "Mất tín hiệu, đang nối lại" (Signal lost, reconnecting) | It reconnects by itself. Check the battery, the Wi-Fi and whether the camera app was closed |
| "Camera có hình nhưng chưa thấy người nào" (Picture but no people) | Ignore it if the room is empty. Otherwise remove the lens cover, turn on a light, and press **Làm mờ nền** to see where the camera points |
| "Camera bị che hoặc quá tối" (Covered or too dark) | Remove what covers it, wipe the lens, add light |
| The USB camera is not found | Unplug it and plug it in again. Close Zoom, Teams and Camera |
| Fewer than 12 frames per second | Close heavy programs (games, virtual machines), lower the phone's resolution, use a cable |
| An alarm without sound | Click the page once and press **Thử còi** (Test siren). Check whether the siren button says "Còi: tắt" (Siren: off), and the Windows volume |
| Constant fight alarms with nothing happening | Check whether the picture is sideways and press Xoay 90°. If it is upright, raise the alarm threshold |
| No skeletons | People are too far away, in the dark or hidden, or the picture is rotated and was not corrected (press Xoay 90°) |
| The black window shows an error and stops | Read the last line of `logs\app.log` and run `setup.bat` again |

## 8. What it cannot do

- **It catches almost no fights that happen straight towards the lens.** Measured with simulated skeletons: up to 45° away from the picture plane it caught over 95%, at 60° about 72–80%, and from 75° only 11–28%. Covering every direction needs a second camera at a right angle, which this version does not support.
- **It still misses many real fights.** On 650 short public clips, it caught about 1 in 3 fights on real security cameras, with about 2 false alarms per 100 normal clips. On clips acted indoors it caught about 7 in 10, with false alarms on about 1 in 10, although the normal clips were chosen to be confusing (hugs, high-fives). Expect less in places unlike the training videos.
- False alarms over many hours have not been measured with the current AI. Before it was added, a tightly packed crowd caused one false alarm about every 13 minutes on average. Test it in your own place before you trust it (part 10).
- Energetic dancing close together, play fighting and martial arts practice can raise false alarms.
- It is less sensitive in the dark, at a distance, with hidden bodies or in crowds. When the fighters are hidden about once a second, it catches about 80% (simulated).
- It does not recognise knives, guns or other weapons.
- A clip shows what happened, **not who it was**.

## 9. Privacy and law

- Only skeleton clips and the log are written to disk. The software does not save the original picture, record sound or recognise faces.
- The original picture still passes through memory while it is processed. Windows may move that memory to its own files (page file, hibernation).
- **A skeleton is not fully anonymous.** People may recognise someone they know by the way they walk, and research shows that computers can identify people from their gait. Do not keep or share clips longer than needed.
- **Làm mờ nền** and **Che khuôn mặt** are for aiming the camera only. In a crowd, some faces may stay visible.
- Under Article 32 of Vietnam's Personal Data Protection Law 91/2025/QH15, people filmed in public places must be told, and recordings may be kept only as long as necessary. **Put up a camera notice.** This is a reminder, not legal advice.
- Pose detection uses Ultralytics YOLO, licensed under AGPL-3.0. To sell or distribute the software without opening its source code, you must buy their commercial license.

## 10. Measure it on your own videos

Prepare two folders: one with fights and one with normal activity. Open PowerShell in the project folder and run:

```powershell
.venv\Scripts\python.exe -X utf8 tools\evaluate.py "D:\videos\fights" "D:\videos\normal"
```

The table shows which videos were caught, missed or wrongly reported. This tool does not save any picture. Add `--threshold 65` to try another threshold, or `--formula` to see the results without the trained AI.
