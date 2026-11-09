# Đánh giá STT với reference 0–31 giây

Các số đo medium ở đây thuộc **version 1**. Version 2 của cùng notebook đã
được lưu để chạy full MP4, chưa thực thi; xem [KAGGLE_MEDIUM_FULL_VIDEO.md](KAGGLE_MEDIUM_FULL_VIDEO.md).

Ngày thực hiện: 05/11/2026, giờ Việt Nam. Mẫu chẩn đoán từ dữ liệu người dùng;
không phải tập test độc lập hoặc kết luận model tốt nhất cho toàn bộ KLTN.

## Reference và phạm vi

Người dùng cung cấp lời chép từ đầu WAV đến giây 31, sau đó xác nhận cách đọc:
`u trên vê`, `u phẩy vê trừ u vê phẩy trên vê bình`, `ca u`, `u mũ vê`, `vê len u`.
Bản ký hiệu gốc giữ nguyên ở `data/references/lecture_demo_00_31.raw.txt`;
bản lời đọc ở `lecture_demo_00_31.spoken.txt`; metadata ghi nguồn và xác nhận.
Loại các phần ngoặc mang tính chú giải lặp lại khi tạo bản lời đọc; không coi
chúng là lần phát âm lặp thứ hai. Không sửa các từ còn lại của người dùng.

Khoảng 0–31 giây tính từ đầu WAV demo, tương ứng khoảng giây 30–61 của video
gốc. Mốc kết thúc do người dùng xác định, chưa có alignment thời gian từng từ.
WAV đánh giá đã kiểm tra đúng 496.000 mẫu PCM mono 16 kHz, khớp từng mẫu với
31 giây đầu của WAV input. Từ chối chấm output 60 giây bằng reference này.

Reference không có trong notebook/dataset/prompt inference. Mọi output là
kết quả pretrained chạy thật trên T4, không sửa tay, không fine-tune hoặc dùng
context thuật ngữ. Ground truth chỉ đưa vào công cụ chấm local sau khi tải output.

## Quy tắc tính

- JiWER 4.0.0. Cùng một hàm chuẩn hóa cho reference và mọi hypothesis: Unicode
  NFC, chữ thường, đổi dấu câu/ký hiệu thành khoảng trắng, gộp khoảng trắng.
- Giữ dấu tiếng Việt và chữ số; không sửa từ sai, không thêm/bớt thuật ngữ.
- WER = (S + D + I) / N: thay từ, bỏ từ, thêm từ chia số token reference.
  Token tách theo khoảng trắng nên thường là âm tiết tiếng Việt; chưa word-segment.
- CER gồm cả khoảng trắng sau chuẩn hóa. Không diễn giải WER thành phần trăm
  sai ngữ nghĩa hoặc độ chính xác của công thức.
- Bản lời đọc có N = 133 token; bản ký hiệu gốc có N = 127. Báo cáo cả hai để
  thấy ảnh hưởng cách ghi công thức. Ví dụ `k` so với `ca`, `KU'` so với `ca u
  phẩy` vẫn có thể bị tính khác; chưa xây normalizer đại số để coi chúng tương đương.
- Một mẫu đã được dùng chẩn đoán và chọn đối chứng, nên không dùng lại làm
  bằng chứng đánh giá tổng quát. Cần tập audio/reference khác để xác nhận.

## PhoWhisper-base và Whisper turbo: kết quả đã đo

Notebook riêng:
<https://www.kaggle.com/code/quyetlengoc/kltn-stt-reference31-20261105>, version 2,
`COMPLETE`; GPU thực tế Tesla T4, cuda:0, FP16.

| Model / giải mã | WER lời đọc | CER lời đọc | S / D / I | WER bản ký hiệu |
|---|---:|---:|---:|---:|
| PhoWhisper-base, pipeline25 auto | 56,39% | 42,12% | 47 / 23 / 5 | 62,99% |
| PhoWhisper-base, pipeline25 vi | 56,39% | 42,12% | 47 / 23 / 5 | 62,99% |
| PhoWhisper-base, direct20 vi greedy | 58,65% | 42,71% | 49 / 26 / 3 | 64,57% |
| Whisper-large-v3-turbo, pipeline25 vi greedy | 42,86% | 36,73% | 23 / 32 / 2 | 37,80% |
| Whisper-large-v3-turbo, direct20 vi greedy | 52,63% | 44,51% | 34 / 34 / 2 | 48,03% |
| Whisper-large-v3-turbo, native long-form31 vi | 46,62% | 36,13% | 37 / 22 / 3 | 42,52% |

Whisper turbo revision: `41f01f3fe87f28c78e2fbf8b568835947dd65ed9`.
PhoWhisper-base revision: `7ebdb9e88f5cc5271fb88f4d642c82ff9388650e`.
Native long-form dùng processor không truncate, `return_timestamps=True`,
`condition_on_prev_tokens=False`; direct20 chia không overlap như notebook chẩn đoán.

Nguồn số liệu, WAV và transcript:

- [Báo cáo so sánh HTML](../artifacts/kaggle-demo/reference31-final-scores/comparison.html).
- [Scores JSON](../artifacts/kaggle-demo/reference31-final-scores/scores.json).
- [Raw inference JSON](../artifacts/kaggle-demo/reference31-v2/phowhisper_reference31/20261105T055347Z-1d395819/diagnostics.json).
- Alignment từng token nằm cùng thư mục scores, cho cả hai kiểu reference.

### Những lỗi nội dung quan trọng

- Chỉ định tiếng Việt không khắc phục output PhoWhisper-base trên mẫu này.
- Nhiều lỗi nằm ngoài công thức; `đạo hàm` bị ghi thành `đảng hàm`/`đạn hàm`,
  `hằng số` bị ghi thành `hàm số`. Không phải chỉ khác cách viết ký hiệu.
- Turbo pipeline có WER thấp hơn base trên mẫu này nhưng bỏ 32/133 token và
  vẫn ghi sai công thức thương/hằng số. Chưa đạt để tự động chọn làm demo chuẩn.
- Turbo native long-form sinh câu `Hãy subscribe cho kênh Ghiền Mì Gõ...`
  không có trong reference. Không xóa câu này để làm đẹp output; giữ nguyên và
  ghi nhận dấu hiệu sinh thêm nội dung không được reference hỗ trợ.
- Tốc độ các lượt chạy nối tiếp chịu hiệu ứng warm-up; không dùng các số đó
  để kết luận model nào nhanh hơn trong benchmark chính thức.

## Đối chứng cuối: PhoWhisper-medium

Notebook riêng <https://www.kaggle.com/code/quyetlengoc/kltn-phowhisper-medium31-20261105>,
version 1, `COMPLETE`; Tesla T4, cuda:0, FP16. Revision checkpoint
`55a7e3eb6c906de891f8f06a107754427dd3be79`. Cùng 31 giây, reference và hàm chấm
như sáu cấu hình trên; processor lấy đúng checkpoint medium.

| Giải mã PhoWhisper-medium | WER lời đọc | CER lời đọc | S / D / I | WER bản ký hiệu |
|---|---:|---:|---:|---:|
| Pipeline25 auto | 37,59% | 27,54% | 29 / 15 / 6 | 39,37% |
| Pipeline25 vi | 37,59% | 27,54% | 29 / 15 / 6 | 39,37% |
| Direct20 vi greedy | 45,11% | 34,93% | 30 / 28 / 2 | 46,46% |

Medium pipeline có tỷ lệ lỗi thấp nhất trong 9 cấu hình trên **mẫu chẩn đoán
này**, nhưng vẫn sai nhiều và còn U+FFFD. Ví dụ nhận `đạo hàm` thành `đạo hàng`
nhiều lần; nhận đúng `hằng số` và thể hiện công thức thương sát reference hơn
base/turbo trong output đã quan sát. Không sửa output bằng từ điển để tính lại
điểm, không dùng reference làm prompt. Chưa đạt để tự chuyển model demo hoặc
kết luận medium tốt nhất cho toàn bộ bài giảng.

- [HTML đối chiếu medium](../artifacts/kaggle-demo/medium31-scores/comparison.html).
- [Scores medium](../artifacts/kaggle-demo/medium31-scores/scores.json).
- [Raw inference medium](../artifacts/kaggle-demo/medium31-v1/phowhisper_medium_reference31/20261105T055742Z-a7bc569c/diagnostics.json).

Đã dừng chạy thêm model sau đối chứng này. Chưa xác định được nguyên nhân
chính của lỗi; chỉ tăng model hoặc đổi cách chia đoạn chưa giải quyết đủ.
Hướng kiểm tra tiếp theo là lấy mẫu speech rõ có reference độc lập làm control,
kiểm tra tương thích giải mã/phiên bản trên control đó và đánh giá trên thêm
đoạn bài giảng. Chưa tự khởi động các bước tiếp theo hoặc fine-tune.

## Cách tái lập phép chấm local

```powershell
Set-Location C:\project\duan
.\.venv\Scripts\python.exe -m pip install -r scripts\requirements-stt-eval.txt
.\.venv\Scripts\python.exe -m unittest discover -s scripts\tests -v
.\.venv\Scripts\python.exe scripts\score_stt_reference.py artifacts\kaggle-demo\reference31-v2\phowhisper_reference31\20261105T055347Z-1d395819\diagnostics.json --output-dir artifacts\kaggle-demo\reference31-final-scores
.\.venv\Scripts\python.exe scripts\score_stt_reference.py artifacts\kaggle-demo\medium31-v1\phowhisper_medium_reference31\20261105T055742Z-a7bc569c\diagnostics.json --output-dir artifacts\kaggle-demo\medium31-scores
```

7 unit test đã đạt; kiểm tra thêm chấm nhầm output 60 giây bị từ chối. Công cụ
chấm xác minh hash parent input, metadata độ dài/start và từng mẫu PCM trước
khi tính. Source notebook để chạy lại ở `notebooks/phowhisper-reference31/`;
không cần upload reference lên Kaggle. Giữ bản ground truth local không vào Git.

Model demo chính và baseline gốc chưa đổi. Mức sai khoảng 70% người dùng nhận
xét trên đoạn 60 giây vẫn được giữ là đánh giá thủ công, không lấy WER 31 giây
để phủ nhận hoặc thay thế nhận xét đó.
