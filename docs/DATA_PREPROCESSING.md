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
- Có thể cấu hình đường dẫn engine và tessdata. Hash các checkpoint ngôn ngữ
  được đưa vào identity để thay checkpoint tạo cache riêng.
- OCR được ưu tiên khi giảm số cờ chất lượng và giữ đủ số lần xuất hiện các
  token số native. Khác biệt số được ghi riêng để đối chiếu. Text OCR được chọn
  mang cờ `ocr_requires_review`, chờ kiểm duyệt trước terminology extraction.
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

`--tesseract` nhận đường dẫn executable riêng và `--tessdata-dir` nhận thư mục
chứa các file `.traineddata`. Các đường dẫn này hữu ích cho môi trường local
riêng. Engine sẽ đọc đúng thư mục checkpoint đã chọn và lưu hash từng model.
Khi dùng đường dẫn mặc định từ engine, adapter lấy vị trí từ `--list-langs`
và kiểm tra các file checkpoint trước khi chạy.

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

## Bổ sung OCR thực tế và bộ review

Đã tạo môi trường Tesseract 5.5.3 từ conda-forge tại
`artifacts/tools/ocr/`, qua Micromamba 2.10.0. Môi trường này là dependency
local, nằm trong thư mục artifacts được Git ignore. Package đi kèm các model
`tessdata_fast` 4.1.0. Bản khóa package đầy đủ nằm ở
`artifacts/tools/ocr-explicit.txt`; metadata tải Micromamba nằm ở
`artifacts/tools/micromamba/download.json`.

Thiết lập tương ứng khi đã có Micromamba tại đường dẫn local hiện tại.

```powershell
.\artifacts\tools\micromamba\micromamba.exe --no-rc create -r C:/project/duan/artifacts/tools/mamba -p C:/project/duan/artifacts/tools/ocr -c conda-forge tesseract=5.5.3 --yes
```

Hướng dẫn tải Micromamba từ nguồn chính thức nằm trong tài liệu công cụ bên dưới.
Các đường dẫn trong lệnh được chọn cho checkout Windows hiện tại. Trên môi
trường khác, truyền executable và tessdata tương ứng bằng hai tham số CLI.

Chạy lại DSA bằng engine này và các snapshot website đã tải.

```powershell
.\.venv\Scripts\python.exe scripts\preprocess_data.py data\algorithmsAndDatastructure --output artifacts\preprocessing\dsa --url https://algs4.cs.princeton.edu/21elementary/ --url https://algs4.cs.princeton.edu/32bst/ --offline --tesseract artifacts/tools/ocr/Library/bin/tesseract.exe --tessdata-dir artifacts/tools/ocr/share/tessdata
```

Thêm `--skip-media` để chỉ chạy tài liệu. Trên bộ DSA thật, OCR đã xử lý 21
trang được gắn cờ, gồm 1 trang ở slide Elementary Sorts, 6 trang ở slide cây
Lec05 và 14 trang ở slide Sorting tiếng Việt. Engine trả mã thành công ở mọi
trang, có 1 trang text OCR rỗng được ghi rõ. Có 16 trang có token số native
vắng trong OCR. Cờ này phục vụ đối chiếu ảnh, với cả khả năng native lấy chữ
ở lớp không hiển thị hoặc OCR bỏ sót số.

Sau các kiểm tra hiện có, 5 trang có OCR được ưu tiên làm ứng viên review,
16 trang tiếp tục dùng text native. Toàn bộ 21 trang vẫn chờ review và các
chunk mang cảnh báo có `eligible_for_terminology=false`. Đây là quyết định
theo heuristic, cần người kiểm duyệt để đánh giá độ đúng của text và sơ đồ.

Xuất bộ đối chiếu từ batch gần nhất sang một thư mục mới.

```powershell
.\.venv\Scripts\python.exe scripts\review_documents.py artifacts\preprocessing\dsa --output artifacts\preprocessing\dsa-review-ocr-v1
```

- `review.html` có 21 ảnh trang nhúng sẵn, text native/OCR và text đang lưu.
  Mở trực tiếp bằng Chrome để đối chiếu offline.
- `review.csv` là mẫu nhãn, mặc định `decision=pending`. Có thể ghi
  `keep_native`, `accept_ocr`, `edit_text`, `needs_visual_review`, kèm text sửa
  và ghi chú. Các ô bắt đầu bằng ký tự công thức được thêm dấu nháy khi xuất
  CSV. `review.json` giữ nguyên text đầy đủ để đối chiếu.
- `review_basis`, request key, source ID và unit ID xác định phiên bản nguồn
  của từng nhãn. Đã kiểm hash cache và ảnh trước khi đưa vào bộ review.
- Công cụ yêu cầu thư mục output mới để bảo toàn nhãn đã nhập. Các quyết định
  hiện được ghi riêng. Bước nhập và áp quyết định vào pipeline sẽ kiểm tra
  mã nguồn/revision tương ứng khi được triển khai.

Lượt offline sau cùng đạt 8/8 cache hit và 0 đầu vào lỗi. Bộ backend đạt 106
test, gồm 30 test preprocessing, bộ nghiên cứu đạt 20 test. Bằng chứng nằm
ở `artifacts/preprocessing/dsa/ocr-validation.json` cùng log
`ocr-offline-validation.jsonl`. Hai model được dùng là `vie` và `eng`, hash
checkpoint được ghi trong từng result và báo cáo kiểm chứng.

Đã kiểm tra cấu trúc HTML, 21 ảnh PNG nhúng và xem trực quan 3 ảnh trang nguồn.
Kiểm tra layout báo cáo trên trình duyệt thuộc bước kiểm tra tiếp theo.
Các nhãn review hiện đều chờ người dùng xác nhận. Luồng PhoWhisper, điểm
WER/CER và chất lượng ánh xạ hình/sơ đồ cần thí nghiệm riêng.

## Tài liệu công cụ

Quy trình nhập quyết định review, chuẩn bị WAV và kiểm tra reference được mô
tả trong [REVIEW_AND_STT_PILOT.md](REVIEW_AND_STT_PILOT.md). Trích xuất ứng
viên TF-IDF/KeyBERT được mô tả trong [TERMINOLOGY_EXTRACTION.md](TERMINOLOGY_EXTRACTION.md).

- [PDFium Python API](https://pypdfium2.readthedocs.io/en/stable/python_api.html)
- [Trafilatura extraction](https://trafilatura.readthedocs.io/en/latest/corefunctions.html)
- [Tesseract command line](https://tesseract-ocr.github.io/tessdoc/Command-Line-Usage.html)
- [Micromamba installation](https://mamba.readthedocs.io/en/latest/installation/micromamba-installation.html)
- [Conda-forge Tesseract recipe](https://github.com/conda-forge/tesseract-feedstock/blob/main/recipe/recipe.yaml)
