# VideoVietDub

Ứng dụng Windows để lồng tiếng Việt cho video YouTube, Bilibili hoặc video có sẵn trên máy. Bạn có thể xử lý nhiều video trong hàng đợi, sửa bản dịch theo từng mốc rồi xuất MP3, MP4, SRT và báo cáo kiểm tra.

## Bắt đầu

Cần **Windows 10 hoặc 11 x64 (Intel/AMD)**. Khuyến nghị **8 GB RAM** và kết nối Internet để tải video từ YouTube hoặc Bilibili, thư viện và mô hình khi dùng lần đầu.

**Chạy từ mã nguồn.** Tải mã nguồn qua **Code → Download ZIP** trên GitHub rồi giải nén, hoặc clone repo bằng Git. Trong thư mục dự án, bấm đúp `Mo-Long-Tieng-Viet.cmd`. Lần đầu, script chuẩn bị Python, Node.js, FFmpeg và các thư viện ứng dụng (kể cả PySide6 cho giao diện).

```powershell
git clone https://github.com/minhhoangcreative/VideoVietDub.git
cd VideoVietDub
.\Mo-Long-Tieng-Viet.cmd
```

**Dùng bộ cài.** Nếu bạn có `VideoVietDub-Setup.exe`, chạy tệp và mở **VideoVietDub** từ Start Menu hoặc lối tắt Desktop. Nếu nhận bộ cài trong ZIP, giải nén trước khi chạy. Các gói Python đã có trong bộ cài. Các mô hình tải khi cần.

## Lồng tiếng một video

1. Dán link YouTube hoặc Bilibili và bấm **Tải và dịch**, hoặc bấm **Chọn video trên máy…**.
2. Kiểm tra lời gốc và sửa bản dịch tiếng Việt theo từng đoạn. Ứng dụng tự lưu bản nháp.
3. Chọn giọng, nghe mẫu và chỉnh tốc độ đọc cho cả dự án hoặc từng đoạn, tối đa **2×**.
4. Dùng **Chỉnh đoạn** để đổi mốc, tách, gộp hoặc hoàn tác. **Phụ đề** có lệnh xuất bản nháp, nhập lại lời Việt và đọc chữ tiếng Trung đã gắn sẵn lên hình. Mở **Kiểm tra độ dài** để xem các dòng báo đỏ và yêu cầu **Gợi ý rút gọn**.
5. Dùng **Thuật ngữ** để giữ cách viết và cách đọc riêng. Dùng **Người nói** để gán giọng dựng sẵn theo nhân vật hoặc theo đoạn.
6. Ở **Xuất tệp**, chọn **Âm thanh nền** và **Khung hình và phụ đề** nếu cần. Có thể giữ khung gốc hoặc chọn 16:9, 9:16, 1:1 và gắn chữ Việt. Bấm **Chốt bản dịch và xuất…** để lấy gói kết quả theo mốc giọng lồng.

Để nhập nhiều video, bấm **Hàng đợi** ở thanh trên. Ứng dụng xử lý lần lượt và giữ từng bản nháp ở **Chờ duyệt** trước khi xuất. [Xem hướng dẫn](HUONG-DAN.md).

## Nhận diện, dịch và tạo giọng

| Công đoạn | Công nghệ |
| --- | --- |
| Tải video trực tuyến | yt-dlp, thêm Node.js cho YouTube |
| Nhận diện ngôn ngữ và chép lời | Faster Whisper |
| Dịch sang tiếng Việt | TranslateGemma 4B qua Ollama hoặc M2M100 |
| OCR phụ đề cứng tiếng Trung (thử nghiệm) | PP-OCRv4 Mobile qua ONNX Runtime trên CPU |
| Tạo giọng | VieNeu-TTS v3 Turbo, VieNeu-TTS v3 Nano, Kokoro, Piper hoặc Microsoft Edge TTS |
| Giao diện | PySide6 (Qt 6), thanh bên điều hướng theo 5 bước |
| Xuất tệp | FFmpeg |

Chọn **M2M100** nếu cần bộ dịch nhẹ hơn. VieNeu, Kokoro và Piper tạo giọng trên máy sau khi tải mô hình. Kokoro dùng ONNX trên CPU, với sáu giọng dựng sẵn. Lần đầu nghe thử hoặc tạo giọng cần tải model khoảng 326 MB vào kho model AI đã chọn. Microsoft Edge TTS cần Internet và gửi văn bản cần đọc đến dịch vụ Microsoft.

## Dựng bộ cài và đóng gói

Máy build cần **Git** và **Inno Setup 6**. Chạy các lệnh dưới đây trong thư mục dự án.

```powershell
.\Xay-Dung-Setup.cmd
.\Dong-Goi-Zip.cmd
```

Lệnh đầu tạo `VideoVietDub-Setup.exe` trên Desktop. Lệnh thứ hai tạo ZIP chứa bộ cài và xác minh SHA-256 của tệp bên trong. Nếu bộ cài nằm ở thư mục khác, chọn tệp trong hộp thoại hoặc kéo tệp `.exe` thả lên `Dong-Goi-Zip.cmd`.

Để cập nhật ứng dụng, đóng VideoVietDub rồi cài đè bằng bộ cài mới vào cùng thư mục. Dự án, cài đặt và mô hình được lưu riêng với thư mục cài ứng dụng.

## Cấu trúc dự án

Repo theo [src layout](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/); mọi mã nguồn nằm trong gói `videovietdub`.

```
VideoVietDub/
├── pyproject.toml              gói Python, ruff, pytest
├── requirements-win-x64.txt    phiên bản khoá cho Windows x64 (bộ cài dùng đúng danh sách này)
├── Mo-Long-Tieng-Viet.cmd      trình khởi chạy: cài môi trường rồi mở ứng dụng
├── Cai-Dat-Windows.ps1         phần cài đặt phía sau trình khởi chạy
├── Xay-Dung-Setup.*            dựng VideoVietDub-Setup.exe (Inno Setup)
├── Dong-Goi-Zip.*              đóng gói ZIP gửi máy khác
├── installer/                  LongTiengViet.iss và setup_offline.py chạy trên máy đích
├── assets/                     logo app_icon.svg và bộ icon .ico/.png do make_icon.py sinh ra
├── docs/screenshots/           ảnh giao diện thật ở các kích thước và tỷ lệ DPI
├── tools/screenshots.py        render ảnh giao diện từ widget thật
├── src/videovietdub/
│   ├── app.py                  điểm vào: python -m videovietdub
│   ├── runtime/                thư mục dữ liệu, lỗi, khoá tệp, VC++ runtime, nhật ký
│   ├── core/                   pipeline không có giao diện: tải, chép lời, dịch, căn giọng, xuất
│   │   └── translation/        TranslateGemma (Ollama) và M2M100
│   ├── tts/                    Edge TTS, Piper, Kokoro, VieNeu (tiến trình con)
│   ├── settings/               thư mục làm việc / xuất, giọng và bộ dịch đã chọn
│   └── ui/                     PySide6: header, thanh bên 5 bước, project header, status bar, từng trang
│       ├── theme.py            design token Light Theme (màu, chữ, khoảng cách, QSS)
│       ├── icons/              bộ icon SVG Lucide (ISC) dùng offline
│       └── branding/           icon ứng dụng nạp tại runtime
└── tests/                      unit (logic), integration (FFmpeg thật, mô hình giả), ui (Qt offscreen)
```

`core/` không import `ui/`; `ui/` là lớp duy nhất chạm vào widget. Các tác vụ nền chạy qua `ui/tasks.py` và báo lại bằng signal Qt. Mọi kích thước trong `theme.py` tính bằng pixel logic; Qt tự nhân theo tỷ lệ DPI của Windows.

## Phát triển

Cần **Python 3.12** trên Windows. Từ thư mục dự án:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements-win-x64.txt -e ".[dev]"
.venv\Scripts\python -m videovietdub       # mở ứng dụng
.venv\Scripts\pytest                        # toàn bộ test, không cần mạng
.venv\Scripts\ruff check . ; .venv\Scripts\ruff format .
.venv\Scripts\python tools\screenshots.py    # render ảnh giao diện vào docs\screenshots
.venv\Scripts\python assets\make_icon.py     # sinh lại app_icon.ico/.png từ app_icon.svg
```

GitHub Actions chạy `ruff` trên Ubuntu và `pytest` trên Windows mỗi khi đẩy lên `main` hoặc mở pull request.

Xem thêm [hướng dẫn chi tiết](HUONG-DAN.md).
