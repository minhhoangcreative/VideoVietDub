# VideoVietDub

Ứng dụng Windows để lồng tiếng Việt cho video YouTube hoặc video có sẵn trên máy. Bạn có thể sửa bản dịch theo từng mốc thời gian trước khi tạo giọng và xuất MP3, MP4.

## Bắt đầu

Cần **Windows 10 hoặc 11 x64 (Intel/AMD)**. Khuyến nghị **8 GB RAM** và kết nối Internet để tải video YouTube, thư viện và mô hình khi dùng lần đầu.

**Chạy từ mã nguồn.** Tải mã nguồn qua **Code → Download ZIP** trên GitHub rồi giải nén, hoặc clone repo bằng Git. Trong thư mục dự án, bấm đúp `Mo-Long-Tieng-Viet.cmd`. Lần đầu, script chuẩn bị Python, Node.js, FFmpeg và các thư viện ứng dụng.

```powershell
git clone https://github.com/minhhoangcreative/VideoVietDub.git
cd VideoVietDub
.\Mo-Long-Tieng-Viet.cmd
```

**Dùng bộ cài.** Nếu bạn có `VideoVietDub-Setup.exe`, chạy tệp và mở **VideoVietDub** từ Start Menu hoặc lối tắt Desktop. Nếu nhận bộ cài trong ZIP, giải nén trước khi chạy. Các gói Python đã có trong bộ cài. Các mô hình tải khi cần.

## Lồng tiếng một video

1. Dán link YouTube và bấm **Tải và dịch**, hoặc bấm **Chọn video trên máy…**.
2. Kiểm tra lời gốc và sửa bản dịch tiếng Việt theo từng đoạn. Ứng dụng tự lưu bản nháp.
3. Chọn giọng, nghe mẫu và chỉnh tốc độ đọc cho cả dự án hoặc từng đoạn, tối đa **2×**.
4. Bấm **Kiểm tra độ dài** để xem các đoạn cần rút gọn. Bấm đúp một dòng trong báo cáo để mở đúng đoạn.
5. Bấm **Chốt bản dịch và xuất…**, rồi mở thư mục kết quả để lấy MP3 và MP4. Bạn có thể đổi thư mục làm việc và thư mục xuất trong **Cài đặt**.

## Nhận diện, dịch và tạo giọng

| Công đoạn | Công nghệ |
| --- | --- |
| Tải video YouTube | yt-dlp và Node.js |
| Nhận diện ngôn ngữ và chép lời | Faster Whisper |
| Dịch sang tiếng Việt | TranslateGemma 4B qua Ollama hoặc M2M100 |
| Tạo giọng | VieNeu-TTS v3 Turbo, VieNeu-TTS v3 Nano, Piper hoặc Microsoft Edge TTS |
| Xuất tệp | FFmpeg |

Chọn **M2M100** nếu cần bộ dịch nhẹ hơn. VieNeu và Piper tạo giọng trên máy sau khi tải mô hình. Microsoft Edge TTS cần Internet và gửi văn bản cần đọc đến dịch vụ Microsoft.

## Dựng bộ cài và đóng gói

Máy build cần **Git** và **Inno Setup 6**. Chạy các lệnh dưới đây trong thư mục dự án.

```powershell
.\Xay-Dung-Setup.cmd
.\Dong-Goi-Zip.cmd
```

Lệnh đầu tạo `VideoVietDub-Setup.exe` trên Desktop. Lệnh thứ hai tạo ZIP chứa bộ cài và xác minh SHA-256 của tệp bên trong. Nếu bộ cài nằm ở thư mục khác, chọn tệp trong hộp thoại hoặc kéo tệp `.exe` thả lên `Dong-Goi-Zip.cmd`.

Để cập nhật ứng dụng, đóng VideoVietDub rồi cài đè bằng bộ cài mới vào cùng thư mục. Dự án, cài đặt và mô hình được lưu riêng trong thư mục dữ liệu.

Xem thêm [hướng dẫn chi tiết](HUONG-DAN.md).
