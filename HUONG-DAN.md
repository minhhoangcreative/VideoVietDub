# Lồng tiếng Việt

Ứng dụng Windows có giao diện tiếng Việt. Bạn có thể tải video YouTube hoặc Bilibili, duyệt bản dịch theo từng mốc thời gian và xuất MP3, MP4 và SRT sau khi chốt.

## Cài và mở trên máy Windows mới

1. Chép tệp ZIP sang máy mới và chọn **Extract All / Giải nén tất cả**.
2. Mở thư mục đã giải nén và bấm đúp **Mo-Long-Tieng-Viet.cmd**. Nếu Windows hiện cảnh báo bảo mật, chọn **Run**. Lần đầu, đợi cửa sổ cài đặt chạy xong, khoảng 5 đến 15 phút tuỳ mạng. Giao diện sẽ tự mở. Các lần sau, bấm đúp cùng tệp để mở.

Máy cần **Windows 10 hoặc 11 x64 (Intel/AMD)**, không chạy trên máy ARM64; khoảng **5 GB** đĩa trống, khuyến nghị **8 GB RAM** và Internet ổn định. Bộ cài tự chuẩn bị Python, Node.js, FFmpeg và các thư viện trong thư mục riêng của tài khoản Windows. ZIP đã kèm bộ Visual C++ Runtime trong thư mục `vc-runtime` nên thường **không cần quyền admin**; nếu thư mục đó bị thiếu và máy chưa có runtime, bộ cài sẽ tải phiên bản chính thức và Windows có thể hỏi quyền cài **một lần**. Bạn không cần cài Git, Python hoặc Node.js trước, không cần tài khoản công ty và không cần API key. Máy công ty có thể chặn script PowerShell hoặc chặn GitHub, PyPI, Hugging Face bằng chính sách nhóm; khi đó cần bộ phận IT mở khóa. [Python để chạy ứng dụng](https://github.com/astral-sh/python-build-standalone/releases/tag/20261124) · [Node.js](https://nodejs.org/en/blog/release/v24.22.3) · [Microsoft Visual C++ Runtime](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/)

Lần phân tích đầu có thể tải thêm khoảng **1 GB mô hình** cho chép lời và M2M100. Nếu dùng **TranslateGemma 4B** (bộ dịch mặc định), lần đầu ứng dụng hỏi trước khi tải thêm khoảng **5 GB** cho Ollama và mô hình; xem mục [Bộ dịch TranslateGemma](#bộ-dịch-translategemma). Nhận diện và dịch chạy trên máy. Tải video trực tuyến và tạo giọng qua Microsoft Edge TTS cần Internet.

### Lệnh có sẵn

Nếu muốn chạy bằng lệnh, mở PowerShell trong thư mục đã giải nén và chọn lệnh phù hợp.

```powershell
# Tu dong cai moi thu can thiet va mo giao dien
.\Mo-Long-Tieng-Viet.cmd

# Tu dong cai va kiem tra thu vien, khong mo giao dien
.\Mo-Long-Tieng-Viet.cmd --check

# Tuy chon khi YouTube doi cach tai video
.\Mo-Long-Tieng-Viet.cmd --update-youtube
```

Lệnh `--check` cài các phiên bản trong `requirements-win-x64.txt` vào môi trường Python riêng rồi kiểm tra Qt (PySide6), FFmpeg và các thư viện. Nếu muốn cài lại các thư viện thủ công, dùng đường dẫn **Python riêng** do lệnh `--check` in ra.

```powershell
& 'DUONG_DAN_PYTHON_RIENG_DA_IN_RA' -m pip install --only-binary=:all: -r .\requirements-win-x64.txt
```

### Đóng gói ZIP gửi máy khác

Bấm đúp **Dong-Goi-Zip.cmd**. Lệnh tìm `VideoVietDub-Setup.exe` trên Desktop và cạnh script. Nếu bộ cài nằm ở thư mục khác, chọn tệp trong hộp thoại hoặc kéo tệp đó thả lên **Dong-Goi-Zip.cmd**. ZIP được tạo trên Desktop. Trên máy nhận, giải nén ZIP và mở `VideoVietDub-Setup.exe`.

Để tạo lại gói ZIP cài qua mạng bằng lệnh cũ, chạy `Dong-Goi-Zip.cmd -Portable` trên máy build có Git.

### Bản cài Setup.exe (VideoVietDub)

**VideoVietDub-Setup.exe** cài ứng dụng và tạo lối tắt từ một tệp. Bộ cài có dung lượng khoảng 280 MB và chứa Python, Node.js cùng thư viện (kể cả PySide6 cho giao diện) để cài offline.

- **Đóng gói:** máy build cần Git và Inno Setup 6 (`winget install --id JRSoftware.InnoSetup -e`, một lần). Bấm đúp **Xay-Dung-Setup.cmd**; tệp `VideoVietDub-Setup.exe` xuất hiện trên Desktop cùng SHA-256. Script tải đúng hai bản Python và Node đã pin trong `Cai-Dat-Windows.ps1`, lấy wheel theo `requirements-win-x64.txt`, sao chép 8 DLL Visual C++ từ System32 và gói mọi thứ bằng LZMA2.
- **Cài trên máy mới.** Bấm đúp `VideoVietDub-Setup.exe` rồi làm theo các bước trên màn hình. Bộ cài chưa ký số. Chương trình cài vào `%LOCALAPPDATA%\Programs\VideoVietDub` theo tài khoản Windows hiện tại. Thư mục dữ liệu mặc định là `%LOCALAPPDATA%\LongTiengViet`. Bộ cài dùng lại `%LOCALAPPDATA%\LongTiengViet-Windows\data` nếu đó là thư mục dữ liệu duy nhất của bản ZIP hiện có.
- **Sau khi cài:** mở qua lối tắt Start menu hoặc Desktop (tuỳ chọn). Lối tắt chạy `pythonw.exe -X utf8 -B -m videovietdub`, không mở cửa sổ lệnh. Lần đầu dùng vẫn tải mô hình và VieNeu như bản ZIP. Để cập nhật yt-dlp khi YouTube đổi cách tải, chạy `Mo-Long-Tieng-Viet.cmd --update-youtube` trong thư mục cài; tệp này đi kèm bản Setup.
- **Gỡ cài.** Mở Settings → Apps hoặc chạy trình gỡ trong thư mục cài. Thư mục dữ liệu, gồm dự án, cài đặt, mô hình và môi trường Python, được giữ lại.
- Bản Setup hỗ trợ Windows 10 và 11 x64 (Intel/AMD).

## Xử lý một video

1. Ở trang **Nguồn video**, chọn **Cân bằng** để ưu tiên chất lượng, hoặc **Nhanh** để giảm thời gian chép lời và dịch. Chế độ **Nhanh** có thể cần sửa thêm ở những câu khó. Ở **Bộ dịch**, giữ **TranslateGemma 4B** để dịch theo ngữ cảnh trên máy, hoặc chọn **M2M100** để dịch nhanh bằng mô hình nhẹ. Dán link YouTube hoặc link video Bilibili dạng `bilibili.com/video/BV…` vào ô **Liên kết video** và chọn **Tải và dịch**. Với Bilibili, tham số `p=` chọn phần cần tải. Mốc xem `t=` được bỏ qua để xử lý toàn bộ phần đã chọn. Nút **Chọn video trên máy…** nhận video bạn đã có. Dùng nội dung bạn có quyền tải và lồng tiếng. Ứng dụng tự chuyển sang trang **Duyệt và tạo giọng** khi có bản nháp; các trang **Chép lời** và **Dịch** cho biết kết quả của hai bước tự động.
2. Chọn từng hàng trong bảng ở trang **Duyệt và tạo giọng** để xem lời gốc, nghe đoạn đó và sửa trong ô **Tiếng Việt**. Bản chỉnh sửa tự lưu. Chọn **Bỏ qua đoạn** nếu bạn muốn đoạn đó im lặng.
3. Ngay trong trang **Duyệt và tạo giọng**, bấm **Chọn giọng** để chọn bộ tạo giọng, giọng đọc hoặc nghe mẫu giọng. Dùng **Nghe gốc** và **Nghe đoạn Việt** để so sánh từng đoạn. **Tạo lại giọng** tạo lại âm thanh của đoạn đang chọn.
4. Ở trang **Xuất tệp**, bấm **Chốt bản dịch và xuất…** rồi xác nhận. Ứng dụng lưu vào thư mục xuất đã đặt trong **Cài đặt**. Khi hoàn tất, bấm **Mở kết quả** để thấy `Tieng Viet.mp3` và `Tieng Viet.mp4`.
5. Bấm **Mở dự án** để mở lại bản nháp. Nếu quá trình phân tích hoặc dịch bị gián đoạn, mở bản đã lưu rồi chọn **Phân tích / dịch tiếp** ở trang **Chép lời** hoặc **Dịch**. Các đoạn tiếng Việt đã sửa sẽ được giữ lại.

Thanh tiến độ hiển thị bước hiện tại và thời gian đã chạy. Phần trăm tính theo thao tác có tên ngay trên thanh, như tải âm thanh, căn lời hoặc xuất từng tệp. Thanh chuyển động trong lúc kết nối hoặc nạp mô hình, khi ứng dụng chưa có đủ số liệu để tính phần trăm.

Chế độ **Nhanh** dùng mô hình nhận diện Whisper Base nhỏ hơn. Lần đầu chuyển sang chế độ này, ứng dụng có thể cần tải mô hình riêng. [Whisper Base](https://huggingface.co/Systran/faster-whisper-base)

### Chất lượng video tải về

Ứng dụng tải luồng tốt nhất YouTube hoặc Bilibili cung cấp cho kết nối hiện tại, ưu tiên độ phân giải rồi FPS. Trang **Nguồn video** hiển thị độ phân giải, FPS và codec thực tế sau khi nhập. Nền tảng cung cấp các luồng đã xử lý từ bản tải lên.

Khi xuất với khung gốc và SRT rời, ứng dụng sao chép luồng hình tương thích MP4 để giữ độ phân giải và FPS. Đổi tỉ lệ hoặc gắn chữ lên hình cần mã hóa lại.

## Bộ dịch TranslateGemma

**TranslateGemma 4B** là bộ dịch mặc định cho dự án mới. Mô hình chạy trong Ollama ngay trên máy, không gửi văn bản lên dịch vụ đám mây. Ứng dụng dịch theo từng nhóm tối đa 10 dòng lời thoại liên tiếp để mô hình thấy ngữ cảnh của cả đoạn, rồi ghép từng dòng trở về đúng mốc thời gian của nó; mốc thời gian vì vậy không hề thay đổi. Tên người, tên sản phẩm, viết tắt và thuật ngữ kỹ thuật được giữ nguyên dạng gốc trừ khi tiếng Việt có cách gọi phổ biến.

- **Tự kiểm tra và cài đặt.** Trước khi dịch, ứng dụng tìm Ollama đang chạy hoặc đã cài trên máy. Nếu chưa có, và bạn đồng ý trong hộp thoại xác nhận, ứng dụng tải bản Ollama 0.40.19 dạng portable (khoảng 1.7 GB, có kiểm tra SHA-256) vào thư mục `ollama` trong thư mục dữ liệu rồi tự khởi động. Không cần quyền quản trị và không thay đổi PATH của Windows. Nếu máy đã có Ollama từ 0.24.0 trở lên, ứng dụng dùng luôn bản đó.
- **Tải mô hình.** Mô hình `translategemma:4b` (khoảng 3.3 GB) được tải qua Ollama về `%USERPROFILE%\.ollama\models`, cùng chỗ với các mô hình Ollama khác nếu bạn đã dùng Ollama. Ứng dụng hỏi trước khi tải Ollama hoặc mô hình lần đầu; cần khoảng 7 GB chỗ trống trên ổ đĩa. Chọn **Không** để dùng M2M100 cho video đó.
- **Máy tính.** Với card NVIDIA (ví dụ GTX 1060), Ollama tự dùng GPU khi driver đủ mới; hãy cập nhật driver NVIDIA nếu muốn chạy GPU. Không có GPU, mô hình chạy trên CPU, khoảng 3–8 giây cho một đoạn trên máy văn phòng. RAM 16 GB là đủ: mô hình chỉ nạp một bản, ngữ cảnh giới hạn ở 4096 token, và sau khi dịch xong mô hình được giải phóng khỏi RAM và VRAM để dành chỗ cho bộ tạo giọng. Chọn **Hủy tác vụ** để dừng lúc tải, lúc chép lời, lúc dịch hoặc lúc tạo giọng.
- **Bộ nhớ đệm.** Bản dịch được lưu trong `translations.sqlite` theo ngôn ngữ gốc, câu chữ và phiên bản mô hình. Dự án dịch lại hoặc chép lời lại dùng kết quả có sẵn, không dịch trùng.
- **Dự phòng.** Nếu Ollama không cài được, không khởi động được hoặc lỗi giữa chừng, ứng dụng tự chuyển sang **M2M100** cho các đoạn còn lại và báo rõ trong thông báo. Chọn **M2M100** ở **Bộ dịch** để dùng trực tiếp; đây là mô hình nhẹ, chạy CPU, không cần Ollama.
- **Nhật ký.** Ollama ghi vào `ollama.log` trong thư mục dữ liệu. Dòng chảy công việc và các bước xử lý lỗi ghi vào `app.log`.

## Nhiều dự án cùng lúc

Mỗi cửa sổ giữ một dự án. Bấm **Cửa sổ mới** trên thanh tiêu đề, hoặc bấm đúp **Mo-Long-Tieng-Viet.cmd** lần nữa, để mở thêm cửa sổ rồi dán link video khác. Cửa sổ này có thể đang chép lời trong khi bạn duyệt bản dịch ở cửa sổ khác. Tiêu đề cửa sổ cho biết dự án đang mở.

- Mỗi cửa sổ nạp riêng mô hình chép lời và dịch, cần khoảng 1,5 GB RAM khi đã chạy, chưa kể VieNeu. CPU được chia sẻ nên hai cửa sổ cùng phân tích sẽ chậm hơn mỗi cửa sổ một mình. Máy 8 GB nên mở tối đa hai cửa sổ.
- Một dự án chỉ mở ở một cửa sổ. Nếu dự án đã mở ở cửa sổ khác, ứng dụng báo và không mở lại, để bản sửa ở hai cửa sổ không ghi đè nhau.
- Lần đầu dùng VieNeu, chỉ một cửa sổ cài môi trường. Cửa sổ khác đợi xong rồi dùng lại.
- Với TranslateGemma, mọi cửa sổ dùng chung một máy chủ Ollama và một mô hình đã nạp, nên RAM không tăng theo số cửa sổ. Lần đầu chỉ một cửa sổ cài Ollama và tải mô hình; cửa sổ khác chờ xong rồi dùng lại. Máy chủ chỉ dừng khi cửa sổ cuối cùng đóng.
- Cài đặt thư mục và giọng đọc được lưu chung cho mọi cửa sổ. Đổi ở cửa sổ nào thì cửa sổ đó áp dụng ngay; cửa sổ khác áp dụng khi bạn mở lại cửa sổ đó. Bấm **Nhật ký** ở thanh trên để xem lỗi gần nhất, nhật ký ứng dụng, VieNeu hoặc Ollama. Nhật ký ứng dụng ghi kèm số tiến trình để phân biệt cửa sổ. Chọn mục trong **Nhật ký** rồi bấm **Xóa log đang xem** để làm trống mục đó. Ứng dụng tiếp tục ghi các thông báo mới.

## Hàng đợi video

1. Bấm **Hàng đợi** trên thanh trên. Dán mỗi link YouTube hoặc Bilibili trên một dòng rồi bấm **Thêm link**, hoặc dùng **Thêm video trên máy…** để chọn nhiều tệp.
2. Bấm **Chạy hàng đợi**. App nhập, chép lời và dịch từng video một. Mỗi video dừng ở **Chờ duyệt**. Bấm **Mở dự án** để xem bản dịch, chọn giọng và xuất. Khi đã có kết quả, hàng đợi hiện **Đã xuất**.
3. **Tạm dừng sau mục này** giúp hoàn tất video hiện tại rồi dừng. **Hủy mục đang chạy** dừng video đó và chuyển tới mục tiếp theo. Nếu đóng hộp thoại đang chạy, app dừng tại bước có thể tiếp tục và lưu hàng đợi. Mở lại rồi bấm **Chạy hàng đợi** để tiếp tục. Nếu chưa lưu được nguồn thì app tải hoặc nhập lại video đó.
4. Chọn mục lỗi rồi bấm **Chi tiết lỗi** để xem video và bước bị gián đoạn. Dùng **Thử lại mục** để đưa mục vào danh sách chờ. Các video khác vẫn tiếp tục xử lý. Chọn **Xóa khỏi hàng đợi** để bỏ hẳn mục đã chọn khỏi danh sách lưu. Bạn vẫn có thể mở bản nháp từ **Mở dự án** và dùng các tệp đã xuất. Với mục đang chạy, bấm **Hủy mục đang chạy** trước khi xóa.

## Thanh bên và các trang

Thanh bên trái có năm bước **Nguồn video, Chép lời, Dịch, Duyệt và tạo giọng, Xuất tệp**. Bấm nút ở góc trái thanh trên để ẩn hoặc hiện menu. Mỗi bước là một trang; bấm vào bước để chuyển trang, hoặc dùng nút ◀ và ▶ ở cuối trang để đi lùi và tiến. Dưới mỗi tên bước là trạng thái: *Chưa bắt đầu*, *Đang chạy*, *Chờ bạn*, *Hoàn tất* hoặc *Cần xử lý*. Thanh dưới cùng của cửa sổ hiện công việc đang chạy, thanh tiến độ, thời gian đã chạy và nút **Hủy tác vụ**. Tiêu đề cửa sổ và dòng đầu trang cho biết dự án đang mở.

Trang **Duyệt và tạo giọng** chia đôi ngang: bảng lời thoại bên trái, trình sửa bên phải; câu dài trong bảng được rút gọn bằng dấu ba chấm, nội dung đầy đủ nằm ở trình sửa. Khi thu hẹp cửa sổ, bảng chuyển lên trên và trình sửa xuống dưới; dùng thanh cuộn của trang để đến trình sửa. Nút ◀ và nút bước kế tiếp ở thanh trạng thái dưới cùng đưa bạn lùi hoặc tiến một bước. Giao diện dùng tỷ lệ hiển thị của Windows ở 100%, 125% hoặc 150%.

Các công cụ như **Kiểm tra độ dài**, **Thuật ngữ**, **Hàng đợi**, **Cài đặt** và **Nhật ký** mở trong cửa sổ chính. **Quay lại** đưa bạn về màn trước. Lỗi, lưu ý và các bước cần xác nhận xuất hiện dưới thanh trên.

## Giữ tiếng gốc và chỉ xuất phụ đề Việt

- Trước khi tải hoặc chọn một video mới, bật **Video mới: chỉ xuất phụ đề Việt** ở màn **Nguồn video**. Với dự án đã mở, dùng **Chỉ xuất phụ đề Việt, giữ tiếng gốc** ở màn **Xuất tệp**. Trong hàng đợi, tùy chọn áp dụng cho các mục thêm mới.
- Duyệt bản dịch rồi bấm **Xuất video và phụ đề Việt…**. App tạo MP4 giữ nguyên luồng âm thanh gốc và tệp SRT dùng mốc bản dịch. Theo mặc định, phụ đề Việt cũng có sẵn trong MP4 để bật/tắt khi phát. Nếu cần chữ luôn hiện, bật **Gắn phụ đề Việt lên hình** trong **Khung hình và phụ đề**.
- Chế độ này bỏ qua nạp và chạy bộ tạo giọng, trộn âm thanh và xuất MP3. Chép lời và dịch vẫn chạy như bình thường.

## Chỉnh mốc, SRT và kiểm tra đầu ra

- Từ **Duyệt và tạo giọng**, chọn một hàng rồi dùng **Chỉnh đoạn** để gõ mốc như `04:48.7`, tách thành hai đoạn hoặc gộp với đoạn sau. Xem lại lời gốc và lời Việt trong hộp thoại trước khi lưu. Dùng **Hoàn tác thao tác đoạn** để khôi phục thao tác gần nhất trong phiên đang mở.
- Dùng **Phụ đề → Xuất SRT để sửa** để lấy bản theo mốc bản nháp. Sau khi sửa tệp UTF-8, dùng **Nhập lời Việt từ SRT**, kiểm tra các dòng được ghép và đánh dấu phần muốn áp dụng. Với mốc đã thay đổi trong SRT, chọn dòng và gán đoạn thủ công. Các mốc dự án được chỉnh qua **Chỉnh đoạn**.
- Trong **Kiểm tra độ dài**, chọn dòng đỏ ghi **Cần rút gọn** rồi bấm **Gợi ý rút gọn**. So sánh hai câu, kiểm tra tên và số liệu, bấm **Nghe thử** để đo thời lượng bằng WAV. Chọn **Áp dụng** để dùng câu gợi ý hoặc **Giữ câu hiện tại**.
- SRT thành phẩm dùng mốc giọng Việt thực tế trong MP4. Sau khi xuất, xem kết quả kiểm tra ngay trên trang **Xuất tệp**. Cảnh báo thiếu lời Việt có kèm mốc và chi tiết trong **Nhật ký**.

## Thuật ngữ, người nói và âm thanh nền

- Trong **Duyệt và tạo giọng → Thuật ngữ**, nhập từ gốc, cách viết tiếng Việt và cách đọc khi cần. Cách viết xuất hiện trong bản dịch và SRT. Cách đọc dùng riêng để tạo giọng. Cách xưng hô đi vào yêu cầu dịch của TranslateGemma cho lần dịch tiếp theo.
- Chọn **Đoạn đang chọn**, **Khoảng đoạn** hoặc **Các đoạn chưa duyệt**, rồi bấm **Xem thay đổi**. Đánh dấu những dòng bạn muốn áp dụng. App thay được cụm xuất hiện nguyên dạng và đánh dấu cụm cần kiểm tra nếu câu dịch dùng cách diễn đạt khác. Dùng menu **Chỉnh đoạn** để đánh dấu đã hoặc chưa duyệt.
- Trong **Người nói → Gán người nói và giọng đoạn**, thêm tên, chọn bộ tạo giọng và một giọng dựng sẵn cho nhân vật. Chọn **Giọng riêng của đoạn** khi muốn dùng giọng khác trong một đoạn. Chọn bộ tạo giọng VieNeu rồi bấm **Nạp giọng** nếu chưa có danh sách.
- **Gợi ý nhóm người nói** thử phân nhóm các đoạn chưa được gán trên CPU. Sửa tên, gộp tên giống nhau và xác nhận các nhóm cần dùng. Các đoạn quá ngắn, tiếng nền lớn hoặc có người nói chồng nhau có thể cần gán tay. Model CAM++ tải khoảng 28 MB lần đầu và được lưu tại kho model AI. [3D-Speaker](https://github.com/modelscope/3D-Speaker) · [Bản ONNX của sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models)
- Trong **Xuất tệp → Âm thanh nền**, chọn **Dùng tệp nền riêng**, rồi đặt âm lượng lời Việt, nền và mức giảm nền khi có lời. **Nghe thử bản trộn** tạo một đoạn ngắn từ đoạn đang chọn hoặc đoạn có lời đầu tiên. MP3 và MP4 dùng cùng bản trộn.
- Chọn **Giữ âm thanh gốc** để trộn lời Việt với toàn bộ tiếng của video, gồm nhạc, hiệu ứng và lời thoại gốc. Có thể chỉnh âm lượng nền và mức tự hạ nền khi lời Việt phát. Chế độ này dùng trực tiếp âm thanh từ video.
- **Tách nền từ video** là tùy chọn thử nghiệm trên CPU. App thông báo dung lượng tải model MDX-Net khoảng 67 MB và cho hủy trong lúc xử lý. Bản nền đã tách được dùng lại cho video của dự án. Nếu nền còn lẫn lời gốc, bạn có thể đổi sang tệp nền riêng hoặc **Chỉ lời Việt**. [Model phát hành cho Ultimate Vocal Remover](https://github.com/TRvlvr/model_repo/releases/tag/all_public_uvr_models) · [Nhóm phát triển UVR và ghi công MDX-Net](https://github.com/Anjok07/ultimatevocalremovergui#credits)

## Khung hình và phụ đề gắn lên video

- Trong **Xuất tệp → Khung hình và phụ đề**, chọn khung gốc hoặc 16:9, 9:16, 1:1. **Giữ đủ hình, thêm viền** giữ trọn hình. **Phủ kín khung, cắt giữa** lấp đầy và có thể cắt phần ở hai mép. Nét đứt trong khung xem trước đánh dấu vùng an toàn của chữ.
- Bật **Gắn phụ đề Việt lên hình** để chỉnh vị trí trên hoặc dưới, cỡ chữ và nền tối. Thay đổi tỉ lệ khung hoặc gắn chữ sẽ mã hóa lại video. Giữ khung gốc với SRT rời sẽ sao chép luồng hình gốc.
- Mỗi lần xuất tạo một thư mục kết quả riêng gồm MP4, MP3, SRT và **Bao cao kiem tra.txt**. SRT và chữ gắn lên hình dùng cùng mốc lời Việt, kể cả khi app đã nới đoạn vào khoảng lặng. Báo cáo liệt kê mốc nghi thiếu tiếng và mốc phải đọc ở tốc độ tối đa.

## OCR phụ đề cứng tiếng Trung

- Sau khi có lời Whisper, mở **Duyệt và tạo giọng → Phụ đề → Đọc phụ đề cứng tiếng Trung…**. Kéo chuột quanh vùng chữ, nhập khoảng thời gian, rồi chọn **Quét phụ đề**. Có thể chọn **Xem khung mốc đầu** để kiểm tra vị trí chữ tại một mốc khác.
- App đối chiếu OCR với Whisper theo từng đoạn và đánh dấu chỗ khác. Bấm đúp ô chữ OCR để sửa, đánh dấu các đoạn đã kiểm tra rồi bấm **Dịch lại các đoạn đã chọn**. Các đoạn được thay quay về trạng thái chưa duyệt. Có thể hoàn tác qua **Chỉnh đoạn** trong phiên đang mở.
- Đây là tính năng thử nghiệm cho chữ tiếng Trung nằm ngang. Nên khoanh sát chữ và tránh logo. Chữ trang trí hoặc phụ đề đổi nhiều lần trong một đoạn Whisper có thể cần chỉnh tay. Model PP-OCRv4 Mobile tải khoảng 16 MB lần đầu, lưu trong kho model đã chọn và đọc hình trên CPU. [Bản ONNX của RapidOCR](https://github.com/RapidAI/RapidOCR/blob/main/python/rapidocr/default_models.yaml) · [Giấy phép model](https://github.com/RapidAI/RapidOCR/blob/main/python/MODEL_LICENSES.md)

## Cài đặt thư mục

- **Thư mục làm việc** chứa video nguồn, bản nháp và âm thanh trung gian. Đổi thư mục sẽ áp dụng cho các dự án mới. Các dự án cũ vẫn xuất hiện trong **Mở dự án** và dùng thư mục hiện có của chúng.
- **Thư mục xuất MP3/MP4** mặc định là **LongTiengViet-Ket-Qua** trên Desktop. Mỗi lần xuất tạo một thư mục con chứa MP4, MP3, SRT và báo cáo kiểm tra. Bạn có thể đổi nơi lưu bất cứ lúc nào trong **Cài đặt** khi ứng dụng đang rảnh.
- **Thư mục model AI** cho phép chọn một ổ còn chỗ trống cho Whisper, M2M100, Piper, VieNeu và TranslateGemma. Trong **Cài đặt**, bấm **Chọn…** ở dòng này, lưu rồi đóng tất cả cửa sổ VideoVietDub và mở lại. **Dùng mặc định** khôi phục các đường dẫn mặc định cho những lần chạy tiếp theo.

Các model đã tải vẫn nằm ở thư mục cũ. Để dùng lại, đóng VideoVietDub và chép các thư mục sau vào nơi mới trước khi mở ứng dụng.

| Model | Thư mục mặc định | Thư mục con trong nơi mới |
| --- | --- | --- |
| Whisper, M2M100, Piper | `models` trong thư mục dữ liệu ứng dụng | `models` |
| VieNeu | `vieneu-hf` trong thư mục dữ liệu ứng dụng | `vieneu-hf` |
| TranslateGemma | `%USERPROFILE%\.ollama\models`, hoặc thư mục `OLLAMA_MODELS` nếu đã cấu hình | `ollama-models` |

Nếu đổi giữa hai nơi lưu đã chọn, chép các thư mục con tương ứng từ nơi cũ. Khi chọn một nơi lưu riêng, VideoVietDub chạy Ollama với kho model đã chọn. Bộ cài Ollama và môi trường Python của VieNeu nằm trong thư mục dữ liệu ứng dụng.

## Âm thanh và dữ liệu

- Khi bật lồng tiếng và chọn **Chỉ lời Việt**, MP3 chứa lời đọc theo mốc thời gian của video. MP4 dùng lời Việt, vì vậy nhạc và hiệu ứng trong luồng âm thanh gốc cũng được thay thế. Đoạn dịch dài có thể được đọc nhanh để khớp hình.
- Whisper nhận diện **ngôn ngữ chính** của video. Video xen kẽ nhiều ngôn ngữ, nhiều tạp âm hoặc nói chồng tiếng có thể cần sửa tay. Những ngôn ngữ mô hình dịch không hỗ trợ vẫn có thể được nhập tiếng Việt thủ công.
- Chép lời và dịch chạy trên máy sau khi tải mô hình. **Hoài Mỹ** và **Nam Minh** gửi lời cần đọc tới dịch vụ Microsoft Edge khi bạn xác nhận xuất. Nếu Edge bị ngắt kết nối, ứng dụng giữ các câu đã tạo và thử lại từng câu. [Edge TTS](https://github.com/rany2/edge-tts)
- **Piper (trên máy)** tạo một giọng Việt riêng sau khi tải mô hình khoảng 63 MB. Có thể dùng giọng này khi Edge gặp lỗi hoặc khi không có Internet. [Piper](https://github.com/OHF-Voice/piper1-gpl) · [Mô hình VAIS 1000](https://huggingface.co/rhasspy/piper-voices/blob/320d5f7f7751a17ef6512d5c23863056c6a11c0f/vi/vi_VN/vais1000/medium/MODEL_CARD)
- **VieNeu-TTS v3 Turbo** là lựa chọn mặc định cho dự án mới khi chưa lưu một lựa chọn khác. **v3 Nano** có mô hình nhẹ hơn và tốc độ cao hơn, phù hợp khi Turbo chạy chậm. Giọng dựng sẵn được lấy từ API SDK. Ứng dụng chạy ONNX Runtime trên CPU, dùng giọng dựng sẵn và tải mô hình chính thức khi cần. [SDK VieNeu](https://docs.vieneu.io/docs/sdk/standard-mode/) · [Turbo](https://huggingface.co/pnnbao-ump/VieNeu-TTS-v3-Turbo) · [Nano](https://huggingface.co/pnnbao-ump/VieNeu-TTS-v3-Nano)
- Lần đầu dùng VieNeu, ứng dụng cài `vieneu==3.8.5` và `onnxruntime==1.32.0` trong môi trường `vieneu-3.8.5` riêng. Cache mô hình nằm ở `vieneu-hf` trong thư mục model AI đã chọn hoặc thư mục dữ liệu mặc định. Nếu VieNeu gặp lỗi, có thể chọn **Microsoft Edge TTS** hoặc **Piper TTS**. Nhật ký VieNeu nằm ở `vieneu.log`.
- Âm thanh được dùng lại theo bộ tạo giọng, giọng và câu chữ. **Tạo lại giọng** chỉ đổi bản đọc của đoạn đang chọn. **Hủy tác vụ** giữ bản dịch và các đoạn đã tạo. Trong lúc Piper đọc một câu, yêu cầu hủy có hiệu lực khi câu kết thúc.
- **Tốc độ dự án** mặc định là 1×. Ứng dụng tự chọn tốc độ từng đoạn từ 1× đến 2× để khớp timeline và hiển thị mức đã tính sau khi nghe thử, kiểm tra độ dài hoặc xuất. Có thể kéo thanh hoặc nhập số để đặt tốc độ ưu tiên cho đoạn. Nếu cần để khớp thời lượng, ứng dụng có thể đọc nhanh hơn mức ưu tiên, tối đa 2×. Bấm **Về tự động** để bỏ mức đặt tay. Bản nghe thử của đoạn có thể là ước tính trước khi kiểm tra toàn bộ.
- Khi chọn một đoạn, **Khoảng lặng sau** hiển thị thời gian từ cuối đoạn đó đến mốc bắt đầu đoạn kế tiếp, hoặc đến hết video. Câu dài chỉ mượn phần cần dùng trong khoảng này. Nếu vẫn thiếu thời gian, ứng dụng có thể mượn tối đa 0,45 giây phía trước rồi tăng tốc tối đa 2×. Nếu câu vẫn chưa vừa, ứng dụng báo mốc cần rút gọn, ví dụ `04:48.7`. Bản xuất Turbo giữ âm thanh 48 kHz. Các đoạn giọng được cân bằng âm lượng trước khi ghép.
- Bấm **Kiểm tra độ dài** để kiểm tra toàn bộ bản dịch trước khi xuất. Danh sách cho thấy thời lượng đọc ở 1×, khung có thể dùng và tốc độ dự kiến. Các đoạn cần chỉnh hiện màu đỏ ở đầu danh sách. Bấm đúp vào dòng đỏ để mở đúng đoạn, rồi kiểm tra lại sau khi sửa. Âm thanh tạo trong lúc kiểm tra được dùng lại khi xuất nếu bạn giữ nguyên câu chữ và giọng.
- Thư mục làm việc mặc định là `%LOCALAPPDATA%\LongTiengViet\projects` trên bản Desktop đã cài, hoặc `%LOCALAPPDATA%\LongTiengViet-Windows\data\projects` trên máy mới. Nếu thư mục cá nhân có chữ không thuộc bảng mã hệ thống, ví dụ tên người dùng tiếng Việt trên Windows tiếng Anh, bộ cài dùng `C:\ProgramData\LongTiengViet-Windows\data\projects` để công cụ nén của Windows đọc được đường dẫn. Cài đặt và `app.log` nằm trong thư mục dữ liệu của ứng dụng. Gói ZIP chỉ chứa ứng dụng, trình cài đặt và bộ Visual C++ Runtime.
- YouTube có thể giới hạn tải theo video hoặc mạng. Nếu một link gặp lỗi, dùng tệp video trên máy hoặc đóng bản ứng dụng này, chạy `--update-youtube` rồi mở lại.

## Thành phần

Ứng dụng dùng PySide6 (Qt 6) cho giao diện, yt-dlp để tải, Faster Whisper để chép lời, TranslateGemma qua Ollama hoặc M2M100 để dịch, Edge TTS, Piper hoặc VieNeu để tạo giọng và FFmpeg để xuất tệp. [yt-dlp](https://github.com/yt-dlp/yt-dlp) · [Faster Whisper](https://github.com/SYSTRAN/faster-whisper) · [TranslateGemma](https://ollama.com/library/translategemma) · [Ollama](https://github.com/ollama/ollama) · [M2M100](https://huggingface.co/facebook/m2m100_418M) · [Bản M2M100 INT8](https://huggingface.co/gn64/M2M100_418M_CTranslate2) · [FFmpeg](https://ffmpeg.org/)

Mã nguồn nằm trong gói `videovietdub` dưới `src/`; xem mục **Cấu trúc dự án** và **Phát triển** trong [README](README.md) để chạy test và kiểm tra mã. PySide6 dùng giấy phép LGPL. Icon giao diện lấy từ bộ [Lucide](https://lucide.dev) (giấy phép ISC, đi kèm trong `ui/icons` nên không cần mạng). Icon ứng dụng là `app_icon.ico` trong thư mục cài, dùng cho lối tắt, trình cài và cửa sổ.

Ollama dùng giấy phép MIT. TranslateGemma dùng [Gemma Terms of Use](https://ai.google.dev/gemma/terms). SDK VieNeu, các mô hình Turbo và Nano cùng giọng dựng sẵn, bộ mã hóa MOSS ONNX và SEA-G2P dùng Apache-2.0. ONNX Runtime dùng MIT. Mô hình và thư viện được tải trực tiếp từ nguồn phân phối ở lần sử dụng đầu. [Giấy phép VieNeu](https://github.com/pnnbao97/VieNeu-TTS/blob/main/LICENSE) · [MOSS ONNX](https://huggingface.co/OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX) · [SEA-G2P](https://pypi.org/project/sea-g2p/0.11.0/) · [ONNX Runtime](https://github.com/microsoft/onnxruntime/blob/main/LICENSE)
