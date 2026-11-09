# Tiền xử lý dữ liệu bài giảng

Cập nhật ngày 09/11/2026, giờ Việt Nam.

## Phạm vi

Module `backend/app/preprocessing/` nhận video/audio, PDF và HTML. CLI gọi
workflow qua service. Adapter xử lý nguồn độc lập với model STT và fine-tuning.

- Audio dùng lại `MediaProcessor.chunks`, chuẩn mono 16 kHz PCM16, đoạn 90 giây.
  `output_dir` là tham số tùy chọn mới; workflow upload hiện có gọi như trước.
- PDF dùng PDFium để lấy text từng trang. Giữ text gốc, text chuẩn hóa, file,
  trang, source ID, SHA-256 và phiên bản parser.
- HTML dùng Trafilatura để lấy phần nội dung, đề mục và code. Giữ snapshot,
  URL gốc, URL cuối, hash và thời điểm tải. URL tải lần đầu cần kết nối mạng.
- Cảnh báo chất lượng gồm ít text, ký tự thay thế, private-use và control.
  Đây là heuristic cần kiểm tra thực tế. Text trích được vẫn có thể sai từ,
  thứ tự đọc hoặc ký hiệu mà các heuristic này chưa phát hiện.
- Khi có Tesseract và các gói ngôn ngữ đã chọn, trang PDF có cảnh báo được OCR.
  Cả text native và OCR đều được giữ. Thiếu engine, OCR lỗi hoặc text còn có
  cảnh báo được ghi vào từng unit và trạng thái `needs_review`.
- Chunks giữ trang/đề mục, unit ID và offset trên text đã chuẩn hóa. Hash nội
  dung và các nhóm trùng hoàn toàn hỗ trợ kiểm tra trùng lặp trước TF-IDF.
  Mỗi occurrence vẫn có nguồn riêng. Trùng gần nghĩa cần được khảo sát thêm.
- Cache theo nội dung, cấu hình và phiên bản adapter. Kết quả được chuẩn bị
  trong workspace riêng rồi publish nguyên thư mục. Cache hit kiểm tra hash
  các file. Lỗi giữ workspace chẩn đoán, lần retry tạo workspace riêng.

## Cài đặt trên Windows

Từ checkout dự án đã có `.venv`.

```powershell
Set-Location C:\project\duan
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-preprocessing.txt
```

OCR dùng Tesseract cài riêng cùng `vie` và `eng`, có executable trên PATH.
Kiểm tra bằng `tesseract --list-langs`. `--ocr-language` chọn ngôn ngữ;
`--no-ocr` tắt bước OCR. Khi thiếu Tesseract, workflow tiếp tục phần trích
text và gắn cờ các trang cần OCR. Ngôn ngữ đã chọn thiếu trên engine hiện có
sẽ tạo lỗi setup rõ ràng.

## Chạy bộ DSA hiện có

```powershell
Set-Location C:\project\duan
.\.venv\Scripts\python.exe scripts\preprocess_data.py data\algorithmsAndDatastructure --output artifacts\preprocessing\dsa --url https://algs4.cs.princeton.edu/21elementary/ --url https://algs4.cs.princeton.edu/32bst/
```

Chạy lại offline bằng snapshot và kết quả đã lưu trong cùng output.

```powershell
.\.venv\Scripts\python.exe scripts\preprocess_data.py data\algorithmsAndDatastructure --output artifacts\preprocessing\dsa --url https://algs4.cs.princeton.edu/21elementary/ --url https://algs4.cs.princeton.edu/32bst/ --offline
```

Thêm `--skip-media` để chỉ chạy tài liệu. Có thể truyền một hoặc nhiều file,
thư mục hoặc lặp `--url`. HTML lưu sẵn trên máy cũng là đầu vào hợp lệ.
CLI hỗ trợ `.pdf`, `.html`, `.htm`, `.mp3`, `.mp4`, `.webm`, `.wav`, `.m4a`.

`--minimum-characters` mặc định 40 cho trang PDF. `--chunk-characters` mặc định
1200. Đây là cấu hình khởi đầu cần đánh giá trên dev. Nội dung ngắn trong một
heading HTML được giữ làm unit riêng. Source ID xác định nguồn theo nội dung,
tên file và URL khi có, nên hai nguồn có nội dung giống nhau vẫn giữ provenance.

## Đọc kết quả

- `latest.json` chỉ tới báo cáo batch gần nhất. Mỗi batch có file JSON riêng.
- `documents/<request_key>/result.json` chứa tổng kết, reader, source và danh
  sách unit cần review. `units.jsonl` giữ native/OCR/raw/clean text và cảnh báo.
  `chunks.jsonl` giữ text theo đoạn cùng vị trí nguồn.
- `media/<request_key>/result.json` chứa số mẫu, thời lượng audio đã giải mã,
  file và hash từng chunk, mốc bắt đầu/kết thúc cộng dồn. `audio/` có các WAV.
- Mỗi kết quả có `input/` giữ bản sao nguồn và `manifest.json` kiểm tra hash.
- `web/` giữ snapshot HTML cùng metadata để chạy lại offline. Các tài nguyên
  ảnh hoặc script liên kết ngoài trang thuộc bước thu thập riêng.
- `.pending/` giữ workspace lỗi để chẩn đoán. Chỉ thư mục đã publish và qua
  kiểm hash được dùng làm cache thành công.

`prepared` cho biết tiền xử lý hoàn tất theo các kiểm tra hiện có.
`needs_review` cho biết có unit cần kiểm tra. Lỗi đầu vào tạo `failed` cho
batch, CLI trả exit code 1 và vẫn ghi kết quả những đầu vào khác đã xử lý.
Batch `needs_review` trả exit code 0 và có trường `review_inputs`.

Thời gian `build_seconds` thuộc lần tạo kết quả gốc. `elapsed_seconds` và
`cache_hit` thuộc lần gọi hiện tại. Các thời gian này đo tiền xử lý dữ liệu.
WER/CER và thời gian inference STT được đo ở pipeline STT riêng.

## Kiến trúc và bước tích hợp

```text
preprocessing/
  domain.py             # Reader, OCR, media interfaces và đơn vị nguồn
  services.py           # Workflow, chất lượng text, chunking, provenance
  storage.py            # Snapshot, hash, publish nguyên thư mục, retry
  infrastructure/
    documents.py        # PDFium, Trafilatura, Tesseract
    media.py            # Adapter dùng lại MediaProcessor
    web.py              # Tải và lưu snapshot HTML, offline
```

CLI là entry point đã kiểm thử. Bước tích hợp tiếp theo là để worker/backend
gọi service với thư mục kết quả riêng theo bài giảng và hiển thị trạng thái,
cảnh báo trên frontend. API nhận URL cần thêm kiểm soát quyền nguồn, giới hạn
tài nguyên và chính sách mạng phù hợp môi trường vận hành. Kiểm tra URL ở
adapter CLI hiện tại chưa thay thế các kiểm soát này.

TF-IDF/KeyBERT sẽ tiêu thụ các chunks đủ điều kiện, cùng tập ứng viên và giữ
nguồn. Mapping Anh–Việt, hiểu hình cây, correction và kiểm duyệt nghi vấn người
giảng nói nhầm là các module kế tiếp. Ground truth dùng cho đánh giá riêng.

## Kiểm thử

```powershell
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m pytest backend\tests -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m unittest discover -s scripts\tests -v
```

`test_preprocessing.py` gồm fixture có nhãn rõ ràng, kiểm tra trích PDF/HTML,
nguồn và offset, OCR thiếu/lỗi, cache hỏng, publish đồng thời, retry trên Windows,
media hỏng và luồng CLI. Test PDFium/HTML cần dependencies preprocessing.
Test fixtures chỉ phục vụ kiểm tra hành vi phần mềm.

## Kết quả kiểm chứng ngày 09/11/2026

Chạy trên Windows với Python 3.14.7 trong `.venv` của checkout hiện tại.
Đã chạy luồng CLI trên dữ liệu DSA thật và chạy lại offline cùng cấu hình.

| Đầu vào | Kết quả tiền xử lý |
|---|---|
| Video buổi 7 | 7449,8670625 giây audio, 83 WAV, khoảng 11,40 giây chuẩn bị ở lần đầu |
| Video tuần 10 | 7195,0280625 giây audio, 80 WAV, khoảng 17,60 giây chuẩn bị ở lần đầu |
| Bốn PDF | 183 trang được trích text và lưu provenance |
| Hai URL Princeton | 88 đơn vị văn bản, có đề mục và snapshot HTML |
| Tổng tài liệu | 271 units, 289 chunks |
| Lượt offline sau cùng | 8/8 cache hit, 0 đầu vào lỗi |

Thời gian chuẩn bị video có cả snapshot và chuẩn hóa/chia audio. Đây là phép
đo một lần trên Windows trong phiên này. Thời lượng audio dựa trên số mẫu WAV
đã giải mã, có thể khác nhẹ thời lượng container.

Có 21 trang PDF được gắn cờ review trên ba file. Nguyên nhân gồm ít text,
control và private-use characters. Máy thiếu Tesseract, nên OCR thực tế là
phần cần bổ sung môi trường và kiểm chứng tiếp. Nhánh chọn kết quả OCR và
xử lý lỗi đã có test fixture riêng. Các ký hiệu toán học có thể gây cờ review
và cần kiểm tra trực quan trước khi quyết định xử lý lại.

Đã kiểm tra hash sáu file đầu vào theo manifest preflight và bốn file baseline
theo bản ghi đã lưu. Đã kiểm tra tính liên tục của mốc audio và tổng số mẫu
các chunk. Bộ backend đạt 98 test, gồm 22 test preprocessing. Bộ công cụ
nghiên cứu hiện có đạt 20 test. Backend có hai cảnh báo deprecation từ
Starlette/TestClient. Pytest trong phiên Codex được chạy ngoài sandbox do
lỗi quyền thư mục tạm của môi trường Windows/Python 3.14.

Bằng chứng máy đọc được nằm ở
`artifacts/preprocessing/dsa/validation.json`. Log lượt offline cuối nằm ở
`artifacts/preprocessing/dsa/offline-validation.jsonl`. Kết quả này xác nhận
workflow tiền xử lý. Inference STT, WER/CER và kiểm tra ngữ nghĩa tài liệu
thuộc đợt thực nghiệm kế tiếp.

## Tài liệu công cụ

- [PDFium Python API](https://pypdfium2.readthedocs.io/en/stable/python_api.html)
- [Trafilatura extraction](https://trafilatura.readthedocs.io/en/latest/corefunctions.html)
- [Tesseract command line](https://tesseract-ocr.github.io/tessdoc/Command-Line-Usage.html)
