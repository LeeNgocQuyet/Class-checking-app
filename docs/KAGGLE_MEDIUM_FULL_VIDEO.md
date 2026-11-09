# Chạy toàn bộ MP4 trong notebook KLTN PhoWhisper Medium31

Cập nhật 05/11/2026, giờ Việt Nam. Dùng **chính notebook hiện có**, lưu version
mới; version 1 là đối chứng 31 giây và vẫn được giữ.

Notebook: <https://www.kaggle.com/code/quyetlengoc/kltn-phowhisper-medium31-20261105>

## 1. Hai file cần upload đã sẵn sàng

Mở thư mục `C:\project\duan\data\kaggle-full-video-input`:

- `calculus_full.mp4`: bản sao byte-identical của video Giải tích gốc, 159.264.575
  byte, dài khoảng **19 phút 32,77 giây**. File gốc trong `data/` giữ nguyên.
- `source_manifest.json`: tên/hash file gốc và bản sao, để truy vết dữ liệu.

File `dataset-metadata.json` cùng thư mục phục vụ CLI; không cần chọn nó khi
upload bằng giao diện. Bản chép chuẩn dùng đánh giá không nằm trong thư mục upload.

## 2. Tạo dataset riêng tư trên Kaggle

1. Đăng nhập tài khoản Kaggle của bạn, chọn tạo **New Dataset**.
2. Đặt tên **KLTN Calculus Full Video**, giữ chế độ **Private**.
3. Upload `calculus_full.mp4` và `source_manifest.json` từ thư mục trên.
4. Nếu cần chọn giấy phép, dùng `Other` và mô tả quyền tác giả thuộc nguồn gốc;
   dataset này phục vụ kiểm tra STT riêng tư, không cấp lại quyền phân phối.
5. Chờ upload và xử lý dataset hoàn tất. Slug dự kiến khi giữ tên trên là
   `quyetlengoc/kltn-calculus-full-video`; dùng slug thực tế Kaggle hiển thị.

Notebook đã lưu cấu hình tìm đúng tên `calculus_full.mp4`, nên không cần đoán
đường dẫn `/kaggle/input/...` hoặc sửa lại các thư mục mount của Kaggle.

### Tùy chọn CLI thay cho giao diện upload

Các lệnh này **tạo dataset riêng tư**, chưa chạy notebook. Chỉ chạy một lần nếu
chưa tạo bằng giao diện; không tạo hai lần cùng slug.

```powershell
$kaggleExe = 'C:\Users\lengo\AppData\Roaming\Python\Python314\Scripts\kaggle.exe'
Push-Location C:\project\duan\data\kaggle-full-video-input
& $kaggleExe datasets create -p . --quiet
Pop-Location
```

Dùng `-p .` ngay trong thư mục upload để tránh lỗi dấu `/` của Kaggle CLI trên
Windows đã gặp trước đây. Không cần đọc hoặc chép thông tin xác thực.

## 3. Mở notebook và gắn video

1. Mở link notebook ở đầu tài liệu và chọn **Edit** trên phiên bản mới nhất.
   Đầu notebook phải có tiêu đề `phiên bản chạy toàn bộ video`.
2. **Add Input / Add Data** → tìm dataset riêng tư vừa tạo → thêm vào notebook.
   Kiểm tra panel input có `calculus_full.mp4`.
3. Settings: **GPU T4**, **Internet On** để tải checkpoint lần đầu.
4. Giữ cấu hình mặc định:

   ```python
   INPUT_FILENAME = 'calculus_full.mp4'
   MODEL_ID = 'vinai/PhoWhisper-medium'
   OUTER_CHUNK_SECONDS = 60
   CHUNK_LENGTH_SECONDS = 25
   GENERATE_KWARGS = {'language': 'vi', 'task': 'transcribe', 'do_sample': False, 'num_beams': 1}
   RUN_TAG = 'full-video-1'
   RESTORE_RUN_DIR = ''
   ```

Không cần đặt `DURATION_SECONDS=1200` hay tăng giới hạn 180 giây. Phiên bản mới
không dùng `-ss`/`-t`: FFmpeg đọc từ đầu đến hết audio.

## 4. Chạy và nhận biết đúng input

Chọn **Save Version → Save & Run All** để chạy một lượt và lưu output của version
đó. Hoặc dùng Run All trong editor để xem trực tiếp, rồi tải ZIP trước khi đóng
session; không mặc định file `/kaggle/working` còn sau khi session mất/reset.

Các cell chạy theo thứ tự:

1. Cài thư viện đã pin như lần thử trước, giữ torch/CUDA sẵn có của Kaggle.
2. Chuẩn bị toàn bộ WAV mono 16 kHz. Với file hiện có, số đo local trước khi
   inference là **1.172,77025 giây**. Cell nghe thử chỉ phát 10 giây đầu; đó không
   phải giới hạn nhận dạng.
3. Tải PhoWhisper-medium revision `55a7e3eb6c906de891f8f06a107754427dd3be79`
   trên `cuda:0`, FP16. Môi trường phải báo Tesla T4.
4. Inference khoảng **20 đoạn**, mỗi đoạn ngoài 60 giây, đoạn cuối 32,77025 giây.
   Pipeline bên trong giữ cửa sổ 25 giây. Mỗi đoạn hoàn tất được lưu checkpoint
   và in tiến độ `1/20`, `2/20` ...
5. Chỉ khi kết thúc mới in `ĐÃ XỬ LÝ HẾT AUDIO` và có `status="completed"`,
   `completed_chunks == total_chunks`. Điều này xác nhận xử lý hết audio, không
   tự xác nhận độ chính xác transcript.

Nếu báo tìm thấy 0 file, kiểm tra dataset đã Add Input và tên file. Dataset WAV
60 giây cũ không chứa MP4 mới. Nếu báo nhiều file cùng tên, chỉ gắn một dataset
chứa `calculus_full.mp4` hoặc đổi tên rõ ràng trong cấu hình.

## 5. Tải kết quả

Tải ZIP được liên kết cuối cell, hoặc tìm ZIP trong panel Output:

```text
/kaggle/working/phowhisper_medium_full/runs/<key-prefix>-results.zip
```

ZIP gồm:

- `transcript.txt`: toàn văn output thô; nếu chưa hoàn tất có dòng `PARTIAL`.
- `result.json`: trạng thái, phạm vi từng đoạn, thời gian và số checkpoint dùng lại.
- `report.html` và `full_audio.wav`: giải nén cùng thư mục rồi mở HTML để nghe/đọc.
- `manifest.json` và `chunks/`: checkpoint để tiếp tục khi có bản sao đã lưu.
- `environment.json`: model, revision, torch/transformers, GPU và dtype.

Mốc đoạn trong JSON/HTML là khoảng audio 60 giây, không phải căn chỉnh chính xác
từng câu/từ; không xuất SRT với timestamp giả. Đoạn rỗng được đánh dấu rõ, không
thay bằng transcript mẫu.

## 6. Chạy tiếp hoặc chạy lại thật

- **Tiếp tục trong cùng session:** chạy lại cell 4, giữ nguyên `RUN_TAG`. Notebook
  dùng các đoạn hoàn tất đã lưu, in số `cache_hits`, xử lý tiếp phần còn lại.
- **Muốn inference lại từ đầu:** đổi `RUN_TAG='full-video-2'` rồi chạy cell 4.
  Kết quả cũ được giữ trong folder khác; không cần xóa checkpoint.
- **Session đã mất/reset:** chỉ resume được nếu đã tải checkpoint hoặc có output
  được Kaggle lưu. Giải nén ZIP, tạo dataset riêng tư chứa `manifest.json` và
  `chunks/`, Add Input, đặt `RESTORE_RUN_DIR` trỏ vào folder chứa hai mục này.
  Model/input/revision/cấu hình/phiên bản thư viện/RUN_TAG phải trùng.
  Đã có unit test restore/không trộn cấu hình; chưa nghiệm thu resume GPU xuyên session.

Nếu lỗi, các đoạn hoàn tất được giữ. `result.json` ghi `status="failed"`, không
coi transcript một phần là kết quả đầy đủ. Tải ZIP một phần nếu có link; với
interrupt trước lúc đóng gói có thể lấy trực tiếp folder checkpoint từ Output.

## 7. Đọc thời gian và đánh giá đúng phạm vi

`inference_seconds_this_attempt` chỉ tính các đoạn inference mới. `cache_hits`
không được coi là tốc độ model. `rtf` toàn lượt chỉ có khi hoàn tất không dùng
cache; tổng thời gian đã lưu của các chunk có thể đến từ nhiều lượt nên không
coi là benchmark mới. Tải model và chuẩn bị audio được ghi riêng.

Chất lượng toàn video **chưa được đánh giá**. WER 37,59% trước đây chỉ thuộc
mẫu đã chấm. Reference 0–31 giây của WAV demo tương ứng giây **30–61** của video
gốc; không lấy nó chấm 31 giây đầu của video đầy đủ. Bản mới có ranh giới ngoài
60 giây, khác thí nghiệm 31 giây, nên không giả định giữ nguyên điểm WER.

## Trạng thái chuẩn bị

- MP4 tên ngắn và manifest đã chuẩn bị local; chưa upload video thay người dùng.
- Đã kiểm tra FFmpeg local trên hết file: 18.764.324 mẫu, 20 đoạn, đọc hết audio
  không bỏ hoặc lặp mẫu. Đây là kiểm tra preprocessing, không phải inference.
- 12 unit test cho scoring/checkpoint/resume/failure đã đạt; các cell compile.
- Bản cập nhật notebook chỉ được gửi bằng `--no-run`, chưa chạy inference toàn
  video trên Kaggle. Version 1 và baseline gốc vẫn giữ nguyên.

Sinh/kiểm tra lại source phiên bản full:

```powershell
Set-Location C:\project\duan
python scripts/build_medium_full_video.py --check
.\.venv\Scripts\python.exe -m unittest discover -s scripts\tests -v
```

`build_medium31_diagnostics.py` là builder của bản đối chứng cũ; không chạy nó
để tái sinh bản full. Có thể dùng lại bản 31 giây qua version 1 trên Kaggle hoặc
file `notebooks/phowhisper-medium-reference31/reference31-version1.ipynb`.
