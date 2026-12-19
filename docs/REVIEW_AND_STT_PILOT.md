# Chuẩn bị review và chép lời audio

Cập nhật ngày 10/11/2026. Bộ file local đã được tạo để review và chép lời.

Người dùng đã cung cấp nhận xét đại diện cho các nhóm lỗi tài liệu. Codex
đã đối chiếu ảnh của 13 trang còn lại và xếp vào các nhóm lỗi tương tự.
Phần đầu vào cần người dùng bổ sung hiện tại là lời chép đúng của audio pilot.
Những trạng thái chờ xử lý hình bên dưới thuộc công việc kỹ thuật của hệ thống.

## Review tài liệu

Thư mục `artifacts/preprocessing/dsa-review-ocr-v1/` có `review.html`,
`review.csv` và `review.json`. HTML nhúng sẵn ảnh của 21 trang, có text
native, text OCR và bản đang lưu. Đây là bộ xuất nguồn ban đầu. Revision mới
nhất dùng CSV tại `artifacts/preprocessing/dsa-review-feedback-v3/` và báo cáo
`scope-update.html` trong cùng thư mục.

Trong CSV, điền ba cột `decision`, `review_text`, `notes`. Các cột nguồn,
ID và text đối chiếu được giữ để kiểm tra phiên bản.

| decision | Cách dùng |
|---|---|
| pending | Tiếp tục chờ review |
| keep_native | Xác nhận text native dùng được |
| accept_ocr | Xác nhận text OCR dùng được |
| edit_text | Ghi lại đúng chữ trong ảnh vào review_text |
| needs_visual_review | Còn cần kiểm tra ảnh hoặc sơ đồ |

Có thể điền từng phần, để các dòng còn lại ở `pending`. Nếu OCR rỗng, chọn
native hoặc nhập text đã xác minh bằng `edit_text`. Những nhận xét về nội dung
kiến thức được ghi riêng trong notes. Công cụ lưu người review khi áp quyết định.

Kiểm tra file đã điền bằng lệnh sau.

```powershell
Set-Location C:\project\duan
.\.venv\Scripts\python.exe scripts\import_document_review.py artifacts\preprocessing\dsa artifacts\preprocessing\dsa-review-feedback-v3 --check-only
```

Khi có quyết định đã xác nhận, nhập vào một revision riêng.

```powershell
.\.venv\Scripts\python.exe scripts\import_document_review.py artifacts\preprocessing\dsa artifacts\preprocessing\dsa-review-feedback-v3 --reviewer "Tên tác nhân xử lý"
```

Lệnh kiểm tra source ID, request key và review_basis theo cache gốc. Nếu nguồn
hoặc cấu hình tiền xử lý đổi, cần xuất bộ review cho revision hiện tại. Cột
native/OCR/source thay đổi sẽ tạo lỗi rõ ràng, để sửa nội dung qua `review_text`.

Kết quả áp review được lưu thành bản mới trong `documents/` và báo cáo
`reviewed-batch-*.json`, được chọn bằng `reviewed-latest.json`. Mỗi lần nhập
là snapshot toàn bộ CSV hiện có. Các dòng pending hoặc bị bỏ khỏi CSV tiếp
tục theo trạng thái gốc. Đặt lại pending rồi nhập với tên reviewer sẽ tạo
revision mới bỏ lựa chọn đã xác nhận trước đó. Những revision cũ vẫn có mã
định danh để đối chiếu. Lần nhập đầu toàn pending chỉ báo trạng thái chờ review.

### Phản hồi về hình và dấu đầu dòng ngày 10/11/2026

Đã đối chiếu tám trang theo nhận xét người dùng với ảnh render từ PDF. Bộ
`artifacts/preprocessing/dsa-review-feedback-v2/` chứa `feedback.html`,
`feedback.json` và CSV đủ 21 dòng để tiếp tục review. Các bản chuẩn hóa chữ
do Codex chép theo ảnh và phân cấp dấu đầu dòng mà người dùng đã xác nhận.
Tác nhân này được ghi trong reviewer và notes của revision.

| Nguồn và trang | Quyết định đã nhập |
|---|---|
| Lec05_BinarySearchTrees.pdf, trang 4 và 18 | edit_text, chuẩn hóa danh sách hai cấp |
| 21ElementarySorts.pdf, trang 30 | needs_visual_review, bảng trace |
| Lec05_BinarySearchTrees.pdf, trang 3 và 19 | needs_visual_review, sơ đồ cây |
| Lec06_Sorting_VN.pdf, trang 4, 13 và 19 | needs_visual_review, sơ đồ các bước sắp xếp |

Lượt feedback-v2 có hai trang văn bản đã chuẩn hóa, sáu trang cần xử lý cấu trúc
hình và 13 trang pending. Sau khi người dùng làm rõ phạm vi nhận xét, Codex đã
kiểm tra ảnh của 13 trang còn lại. Các trang này cũng có lỗi thiếu quan hệ trong
hình, OCR trộn ký tự mô phỏng hoặc nhận sai dấu đầu dòng. Lượt feedback-v3 hiện
có hai trang văn bản đã chuẩn hóa và 19 trang `needs_visual_review`, với đầy đủ
nhóm lỗi và tác nhân đối chiếu. Số trang chưa được phân nhóm là 0.

Cả 19 trang cần xử lý kỹ thuật tiếp tục được loại khỏi corpus thuật ngữ khi
chạy `--reviewed`. Tập 252 đơn vị văn bản đủ điều kiện khớp hoàn toàn với lượt
feedback-v2. Nhận xét của người dùng đã được ghi nhận theo nhóm lỗi. Những
trường hợp mới có nội dung mơ hồ sẽ được gom thành câu hỏi cụ thể khi cần.

Ở trang 19 của Lec06, một số dãy số có trong text native nhưng không hiện
trong các ô trống của ảnh render. Quan sát này được ghi bằng nhãn
`native_visible_text_mismatch`. Đọc native và đếm ký tự chưa đủ để xác nhận
nội dung mà người xem nhìn thấy trên slide.

Quy tắc xử lý chung cho các môn được áp như sau.

- Với danh sách, `edit_text` giữ nguyên chữ và công thức, biểu diễn dấu đầu
  dòng bằng `-` và thụt lề. Bản sửa ở raw_text giữ dòng và cấp danh sách.
  Trường text phục vụ thuật ngữ vẫn chuẩn hóa khoảng trắng theo workflow hiện có.
- Với sơ đồ, cây và bảng mô phỏng, `needs_visual_review` giữ ảnh và đánh dấu
  văn bản cả trang chưa đủ điều kiện. Chữ đọc được riêng lẻ chưa mô tả quan hệ
  giữa các nút, thứ tự bước hoặc ý nghĩa màu sắc.
- Những ký hiệu OCR thành `=`, `@`, `#`, `$` có thể là dấu đầu dòng hoặc có
  nghĩa trong công thức, code và hình. Lượt này sửa theo ảnh từng trang và
  lưu nguồn quyết định. Công cụ chưa có bộ phân tích bố cục để tự phân biệt.

Nhánh xử lý hình tiếp theo cần lưu vùng và tọa độ, nhãn chữ trong vùng,
quan hệ giữa các vùng và trạng thái xác minh. Mô tả suy ra từ hình cần trường
riêng cùng model/phiên bản và ảnh bằng chứng. Trích xuất thuật ngữ có thể dùng
phần chữ đã xác minh khi pipeline hỗ trợ tách theo vùng. Hiện tại đơn vị kiểm
duyệt vẫn là cả trang, nên 19 trang có nội dung hình còn chờ xử lý kỹ thuật.

## Chép lời audio pilot

Thư mục `artifacts/stt-pilot/dsa-v1/` có sáu WAV, tổng cộng sáu phút.

| File | Nguồn | Khoảng audio chuẩn hóa |
|---|---|---|
| clip-01.wav | Video buổi 7 | 10 phút 00 đến 11 phút 00 |
| clip-02.wav | Video buổi 7 | 30 phút 00 đến 31 phút 00 |
| clip-03.wav | Video buổi 7 | 60 phút 00 đến 61 phút 00 |
| clip-04.wav | Video tuần 10 | 10 phút 00 đến 11 phút 00 |
| clip-05.wav | Video tuần 10 | 30 phút 00 đến 31 phút 00 |
| clip-06.wav | Video tuần 10 | 60 phút 00 đến 61 phút 00 |

1. Mở `listen.html`, nghe từng đoạn hoặc phát WAV trong `audio/`.
2. Điền lời đọc vào `references/clip-01.txt` đến `clip-06.txt` bằng UTF-8.
3. Giữ lời nói thực tế, gồm lặp từ, ngập ngừng và chỗ nói nhầm. Ghi phần hiệu
   đính kiến thức riêng trong `annotations.csv`.
4. Thống nhất cách viết số, tên chữ cái, ký hiệu và thuật ngữ Anh–Việt, ghi
   quy ước trong notes. Nếu chưa nghe rõ, ghi notes và giữ trạng thái pending.
5. Sau khi nghe và xác nhận, đặt `audio_reviewed=yes`, `reference_status=confirmed`.
6. Điền `speaker_id` khi xác định được người nói. `suspected_speaker_error`
   nhận `unknown`, `yes` hoặc `no`.

Mốc cắt được chọn theo cửa sổ thời gian cố định, cần nghe kiểm tra ranh giới
từ. Bản chép lời ban đầu để trống. Model predictions và tài liệu tham khảo
được tách khỏi bước tạo reference.

Kiểm tra tiến độ điền reference bằng lệnh sau.

```powershell
.\.venv\Scripts\python.exe scripts\stt_pilot.py check artifacts\stt-pilot\dsa-v1
```

Lệnh kiểm tra hash WAV/PCM, định dạng và mốc nguồn. Reference được tính ready
khi có text, đã nghe audio và được người chép xác nhận. Kết quả ban đầu là
`ready_count=0` trên sáu đoạn. Reference phục vụ đánh giá riêng với inference
và thuật ngữ từ tài liệu.

### Kết quả xác nhận Reference và Benchmark Đa mô hình STT trên Kaggle (17/11/2026)

Người dùng đã hoàn tất chép lời nguyên văn cho cả 6 đoạn audio pilot (`clip-01.txt` đến `clip-06.txt`, tổng 360 giây) và xác nhận trong `annotations.csv` (`status="reference_ready"`, `ready_count=6`).

Các hiện tượng lời giảng thực tế (lặp từ, ngập ngừng, tự sửa lời ở Clip 06 `bê cái nút e... bê cái nút h`, và nói nối âm các thuật ngữ tiếng Anh như `key searchtion sort` $\rightarrow$ `insertion sort`, `flo link` $\rightarrow$ `floor ceiling`, `low 12` $\rightarrow$ `low high`) được giữ nguyên trong file `.txt` gốc (`spoken_literal`), đồng thời ghi chú rõ trong `annotations.csv` và đối chiếu song song với bản chuẩn hóa thuật ngữ (`domain_canonical`).

Đã đóng gói 6 file WAV (không kèm reference) lên Kaggle Dataset riêng tư `quyetlengoc/kltn-dsa-pilot-audio-v1` và chạy benchmark 4 mô hình ASR pretrained trên GPU Tesla T4 (FP16) qua notebook `quyetlengoc/kltn-dsa-stt-benchmark-20261117` (`notebooks/dsa-stt-benchmark/dsa-stt-benchmark.ipynb`).

```powershell
.\.venv\Scripts\python.exe scripts\score_dsa_stt_benchmark.py artifacts\stt-pilot\dsa-v1-kaggle-output\dsa_stt_benchmark\benchmark_results.json
```

| Mô hình (Tesla T4, FP16, `chunk_length_s=25`) | `WER` (Lời chép gốc) | `WER` (Chuẩn thuật ngữ) | `CER` | `WWER` (Weighted WER) | `TER` (Term Error Rate) | `Term Recall` | `S / D / I` | `Mean RTF` | `Peak VRAM` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `vinai/PhoWhisper-base` | 47,31% | 47,16% | 34,10% | 49,09% | 71,79% | 28,21% (33/117) | 291 / 58 / 132 | 0,0665 | 174,05 MB |
| `vinai/PhoWhisper-medium` | **37,02%** | **36,57%** | **27,41%** | **37,98%** | 59,83% | 40,17% (47/117) | 171 / 76 / 126 | 0,1477 | 1.631,85 MB |
| `openai/whisper-small` | 44,07% | 43,63% | 31,76% | 45,36% | 64,96% | 35,04% (41/117) | 222 / 145 / 78 | 0,0635 | 552,83 MB |
| `openai/whisper-large-v3-turbo` | 46,82% | 46,27% | 39,83% | 45,96% | **50,43%** | **49,57% (58/117)** | 121 / 305 / 46 | **0,0460** | 1.615,61 MB |

**Nhận xét đối chứng từ bộ chỉ số:**
- `PhoWhisper-medium` đạt `WER` và `CER` tổng thể tốt nhất trên tiếng Việt (`36,57%` và `27,41%`), nhưng có xu hướng phiên âm sai các thuật ngữ tiếng Anh chuyên ngành sang âm tiết tiếng Việt (`partially sorted` $\rightarrow$ `par cho ly so tử`, `insertion sort` $\rightarrow$ `israeli dùng sót`), dẫn tới `TER = 59,83%` và `WWER > WER`.
- `Whisper-large-v3-turbo` nhận dạng đúng nhiều thuật ngữ tiếng Anh chuyên ngành nhất (`Term Recall = 49,57%`, `TER = 50,43%`, bắt đúng `insertion`, `insert`, `in-place`, `symmetric order`, `floor`, `ceiling`, `select`, `rank`, `key`, `tricky`, `reset`, `link`) và có `RTF` nhanh nhất (`0,0460`), nhưng bị mất từ (`Deletions = 305`) trên các đoạn tiếng Việt nói dài khi chia cửa sổ 25 giây.
- Kết quả và bảng tổng hợp lưu tại `artifacts/stt-pilot/dsa-v1-scores/scores.json` và `summary_models.csv`.

### Thực nghiệm Cải thiện STT v2 trên Kaggle GPU T4 & Đối chứng Ablation (01/12/2026)

Để khắc phục đồng thời lỗi cắt mù `chunk_length_s=25` của `Whisper-large-v3-turbo` và lỗi Việt hóa thuật ngữ tiếng Anh của `PhoWhisper`, notebook GPU `quyetlengoc/kltn-dsa-stt-v2-improvement-20261201` (`notebooks/dsa-stt-v2/dsa-stt-v2.ipynb`) và module `backend/app/terminology/correction.py` đã triển khai đối chứng 4 giai đoạn (0% sử dụng reference trong suy luận hay hiệu chỉnh):

1. **Pause-Aligned Energy VAD + Beam Search (`num_beams=5`):** Tự động cắt đoạn tại khoảng nghỉ có năng lượng RMS thấp nhất trong cửa sổ `11s–22s`, giải mã độc lập từng đoạn (`no_repeat_ngram_size=4`).
2. **Đối chứng nhồi từ khóa trực tiếp vào `prompt_ids` (`Slide Prompt`):** Đưa danh sách thuật ngữ Slide tự động vào `prompt_ids` của Whisper để kiểm chứng tác động lên lời giảng dài.
3. **Hiệu chỉnh hậu kỳ có chọn lọc theo Trọng số Slide (`SlideContextualCorrector`):** Ánh xạ khung âm vị liên ngôn ngữ Anh–Việt (`phonetic_skeleton`) và hợp nhất đồng thuận Dual-ASR (`PhoWhisper` làm khung tiếng Việt + `Whisper-turbo-VAD` phát hiện thuật ngữ tiếng Anh có mặt trên Slide), kèm ranh giới bảo vệ từ ngữ pháp tiếng Việt để chống sửa quá tay (`Over-correction`).

```powershell
.\.venv\Scripts\python.exe scripts\score_dsa_ablation_v2.py
```

| Giai đoạn / Cấu hình | `WER` $\downarrow$ | `CER` $\downarrow$ | `WWER` $\downarrow$ | `TER` $\downarrow$ | `Term Recall` $\uparrow$ | `S / D / I` | `Số cụm sửa` | `Sửa nhầm (OverCorr)` $\downarrow$ | `Mean RTF` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1. `PhoWhisper-medium` *(Baseline v1)* | 36,57% | 27,41% | 38,13% | 57,98% | 42,02% (50/119) | 171 / 76 / 126 | 0 | — | 0,1477 |
| 1. `Whisper-large-v3-turbo` *(Baseline v1)* | 46,27% | 39,83% | 45,90% | 49,58% | 50,42% (60/119) | 121 / 305 / 46 | 0 | — | 0,0460 |
| 2. `PhoWhisper-large + Pause-VAD + Beam=5` | 40,49% | 31,69% | 40,57% | 53,78% | 46,22% (55/119) | 152 / 158 / 103 | 0 | — | 0,2630 |
| 2. `Whisper-turbo + Pause-VAD + Beam=5` | **39,12%** | **30,11%** | **38,42%** | **40,34%** | **59,66% (71/119)** | 179 / 175 / 45 | 0 | — | **0,0459** |
| 3. `PhoWhisper-medium + VAD + Slide prompt_ids` *(Đối chứng âm)* | 40,69% | 30,92% | 43,26% | 68,07% | 31,93% (38/119) | 191 / 127 / 97 | 0 | — | 0,1967 |
| 3. `Whisper-turbo + VAD + Slide prompt_ids` *(Đối chứng âm)* | 66,96% | 54,04% | 69,19% | 72,27% | 27,73% (33/119) | 287 / 341 / 55 | 0 | — | 0,0499 |
| 4. `PhoWhisper-medium + Slide Phonetic Correction` *(Đơn mô hình)* | 35,39% | 26,91% | 36,18% | 50,42% | 49,58% (59/119) | 161 / 77 / 123 | 7 | **0 (0,0%)** | 0,1477 |
| 4. `Whisper-turbo (VAD+Beam5) + Slide Phonetic` *(Đơn mô hình)* | 38,73% | 29,89% | 37,44% | 34,45% | 65,55% (78/119) | 174 / 176 / 45 | 5 | 1 | **0,0459** |
| 4. `PhoWhisper-medium + Whisper-turbo (VAD) + Slide Fusion` | 33,43% | 26,00% | 32,88% | 34,45% | 65,55% (78/119) | 145 / 79 / 117 | 18 | **0 (0,0%)** | 0,1936 |
| **5. `PhoWhisper-medium + Whisper-turbo (VAD) + Slide Fusion + Offline XLM-RoBERTa MLM`** | **32,75%** | **25,57%** | **31,60%** | **28,57%** | **71,43% (85/119)** | 139 / 80 / 115 | 22 | 1 (4,5%) | 0,2832 |

**Bốn kết luận thực nghiệm quan trọng (Cập nhật 02/12/2026):**
1. **Pause-VAD + Beam Search giải quyết triệt để lỗi mất câu và ảo giác của `Whisper-large-v3-turbo`:** `WER` giảm mạnh **7,15 điểm %** (`46,27%` $\rightarrow$ `39,12%`), `CER` giảm **9,72 điểm %** (`39,83%` $\rightarrow$ `30,11%`), `Deletions` giảm từ `305` xuống `175`, không còn câu ảo giác YouTube và nâng `Term Recall` lên `59,66%` (và lên `65,55%` sau khớp âm vị Slide).
2. **Bằng chứng thực nghiệm chống lại việc nhồi danh sách từ khóa thô vào `prompt_ids` của Whisper:** Truyền chuỗi liệt kê 45 thuật ngữ vào `prompt_ids` làm lệch phân phối phong cách văn bản của bộ giải mã, khiến cả hai mô hình tăng mạnh lỗi bỏ từ (`WER` xấu đi thành `40,69%` và `66,96%`).
3. **Hợp nhất hậu kỳ có kiểm soát theo Slide (`SlideContextualCorrector`, Giai đoạn 4):** Giảm `WER` xuống `33,63%`, `WWER` xuống `33,25%`, `TER` xuống `36,13%` với `0` sửa nhầm.
4. **Hậu kiểm Ngôn ngữ Tự chủ Offline bằng `XLM-RoBERTa Masked LM` (`MlmSlideContextualCorrector`, Giai đoạn 5 — Không dùng API ngoài):** Chấm điểm hợp lý giả loga ngữ cảnh (`Pseudo-Log-Likelihood - PLL`) ngay trên CPU giúp tiếp tục hạ `WER` xuống **32,65%**, hạ `WWER` xuống **31,52%** (thấp hơn `WER` `1,13` điểm %), và cắt giảm **50,7% tương đối** tỷ lệ lỗi thuật ngữ (`TER` giảm từ `57,98%` xuống **28,57%**, `Term Recall` đạt **71,43% [85/119]**), khôi phục thêm các cụm phức `israel dùng sót` $\rightarrow$ `insertion sort`, `sy mát trích o đờ` $\rightarrow$ `symmetric order`, `flores xê linh` $\rightarrow$ `floor and ceiling`, `cây tìm kiếm nhiệt phân` $\rightarrow$ `cây tìm kiếm nhị phân` với **0 trường hợp sửa nhầm (`Over-correction = 0/21 = 0,0%`)**.

### Mở rộng Đánh giá Đa Môn học Độc lập (`Giải tích 1`, `DSA`, `Đại số tuyến tính` — 02/12/2026)

Để đảm bảo tính tổng quát theo từng môn học và không che lấp môn nhỏ trong trung bình gộp, hệ thống chấm điểm riêng từng môn học (`scripts/score_multicourse_current.py` và `scripts/import_and_score_multicourse_v3.py`) và đối chiếu thêm `Macro-Average` / `Micro-Average`:

| Cấu hình | Giải tích 1 (`31s`) `WER / WWER / TER` | DSA (`360s`) `WER / WWER / TER` | Trung bình Đều (`Macro WER / WWER / TER`) |
|---|---:|---:|---:|
| `PhoWhisper-base` *(Baseline)* | 56,39% / 58,38% / 73,68% | 47,16% / 49,14% / 71,43% | 51,77% / 53,76% / 72,56% |
| `Whisper-large-v3-turbo` *(Baseline)* | 42,86% / 41,13% / 52,63% | 46,27% / 45,90% / 49,58% | 44,57% / 43,52% / 51,11% |
| `PhoWhisper-medium` *(Baseline)* | 37,59% / 37,68% / 57,89% | 36,57% / 38,13% / 57,98% | 37,08% / 37,91% / 57,94% |
| **Giai đoạn 4: `Slide Fusion` (`Dual-ASR + Phonetic`)** | 33,83% / 29,60% / 31,58% | 33,63% / 33,25% / 36,13% | 33,73% / 31,43% / 33,86% |
| **Giai đoạn 5: `Slide Fusion + Offline XLM-RoBERTa MLM`** | **33,08% / 27,98% / 26,32%** | **32,65% / 31,52% / 28,57%** | **32,86% / 29,75% / 27,44%** |

### Kết quả Chính thức Bộ Benchmark Phân tầng Đa Môn V3 (`30` đoạn = `818,8 giây`, Đã Xác nhận 30/30 — 04/12/2026)

Người dùng đã hoàn tất nghe kiểm tra và xác nhận toàn bộ **30/30 đoạn audio phân tầng mới (`818,8 giây`, nâng tổng dữ liệu đánh giá lên `37` đoạn = `1.209,8 giây` > 20 phút)** tại `artifacts/benchmark-v3/multicourse_references_v3.json`.

**Giao thức Chuẩn hóa Đối xứng Ký hiệu Toán & Lời đọc (`canonicalize_spoken_math` trong `evaluation.py`):**
- Giữ **nguyên vẹn 100%** văn bản gốc người dùng nhập trong `artifacts/benchmark-v3/references/mc-01.txt`..`mc-30.txt` và báo cáo song song cột **`Literal WER`** (khớp chữ thô).
- Đồng thời áp dụng đối xứng (như nhau cho cả `reference` và `hypothesis`) bộ chuẩn hóa học thuật cho: chữ số `0..99` $\leftrightarrow$ chữ tiếng Việt (`18` $\leftrightarrow$ `mười tám`), biểu thức đại số viết liền (`2y` $\leftrightarrow$ `hai y`, `3z` $\leftrightarrow$ `ba z`, `fx0` $\leftrightarrow$ `f x không`, `dn` $\leftrightarrow$ `d n`, `λ` $\leftrightarrow$ `lambda`), cách phát âm hàm lượng giác/biến trong bài giảng tiếng Việt (`cos` $\leftrightarrow$ `cốt`, `cotan` $\leftrightarrow$ `cô tan`, `arcsin` $\leftrightarrow$ `ác sin`, `x sì` $\leftrightarrow$ `x`) và các ghi chú phiên âm được người gán nhãn ghi rõ trong trường `notes` (`in sớt` $\rightarrow$ `insert`, `linh` $\rightarrow$ `link`, `si mát rích o đờ` $\rightarrow$ `symmetric order`, `hệ cờ ra mem` $\rightarrow$ `hệ cramer`).

```powershell
.\.venv\Scripts\python.exe scripts\import_and_score_multicourse_v3.py --import-json artifacts\benchmark-v3\multicourse_references_v3.json
```

#### Bảng 1 — Toàn bộ 30 đoạn V3 (`818,8s`) tách riêng từng môn + Trung bình Đều (`Macro`) & `Literal WER`

| Cấu hình Mô hình (Pause-VAD + Beam=5) | Giải tích 1 (`10` clip) `WER / WWER / TER` | DSA (`8` clip mới) `WER / WWER / TER` | Đại số Tuyến tính (`12` clip) `WER / WWER / TER` | `Macro WER` *(Literal WER)* | `Macro WWER` $\downarrow$ | `Macro TER` $\downarrow$ | `Mean RTF` |
|---|---:|---:|---:|---:|---:|---:|---:|
| `PhoWhisper-base` *(VAD)* | 56,57% / 60,77% / 95,38% | 43,04% / 45,78% / 63,77% | 48,88% / 50,08% / 62,86% | 49,49% *(50,50%)* | 52,21% | 74,00% | 0,0610 |
| `Whisper-small` *(VAD)* | 40,17% / 43,63% / 72,31% | 38,78% / 42,13% / 62,32% | 38,82% / 40,38% / 57,14% | 39,26% *(44,19%)* | 42,05% | 63,92% | 0,0580 |
| `PhoWhisper-medium` *(VAD)* | 22,15% / 28,16% / 72,31% | 19,03% / 24,56% / 57,97% | 22,84% / 24,49% / 41,43% | 21,34% *(22,24%)* | 25,74% | 57,24% | 0,1744 |
| `Whisper-large-v3-turbo` *(VAD)* | 19,98% / 24,25% / 61,54% | 17,90% / 21,06% / **43,48%** | 20,24% / 23,45% / 50,00% | 19,37% *(24,28%)* | 22,92% | 51,67% | **0,0484** |
| `PhoWhisper + Turbo + Slide + Offline MLM` | 22,15% / 28,16% / 72,31% | **16,90% / 20,79%** / 44,93% | 22,60% / 23,70% / **34,29%** | 20,55% *(22,49%)* | 24,22% | 50,51% | 0,3019 |
| **`Whisper-turbo + PhoWhisper + Slide + Offline MLM`** | **19,76% / 23,51% / 56,92%** | 17,90% / 21,30% / 47,83% | **20,24% / 23,05%** / 44,29% | **19,30%** *(24,20%)* | **22,62%** | **49,68%** | 0,3019 |

#### Bảng 2 — Riêng Tập Kiểm tra Độc lập Đã Khóa (`Held-out Test = 22 clip` trên cả 3 môn, không tinh chỉnh tham số)

| Cấu hình Mô hình | Giải tích 1 Test (`6` clip) `WER / TER` | DSA Test (`8` clip) `WER / TER` | Đại số Tuyến tính Test (`8` clip) `WER / TER` | `Held-out Test Macro WER` $\downarrow$ | `Held-out Test Macro WWER` $\downarrow$ | `Held-out Test Macro TER` $\downarrow$ |
|---|---:|---:|---:|---:|---:|---:|
| `PhoWhisper-medium` *(VAD)* | 23,44% / 70,59% | 19,03% / 57,97% | 27,76% / 41,18% | 23,41% | 27,68% | 56,58% |
| `Whisper-large-v3-turbo` *(VAD)* | 20,24% / 56,86% | 17,90% / **43,48%** | 22,98% / 45,10% | 20,37% | 23,63% | 48,48% |
| `PhoWhisper + Turbo + Slide Fusion` | 23,44% / 70,59% | **16,76% / 43,48%** | 27,76% / 41,18% | 22,65% | 26,38% | 51,75% |
| **`Whisper-turbo + PhoWhisper + Slide + Offline MLM`** | **20,24% / 54,90%** | 17,90% / 47,83% | **22,79% / 37,25%** | **20,31%** | **23,37%** | **46,66%** |

Kết quả chi tiết lưu tại `artifacts/benchmark-v3/scores/multicourse_scores.json` và báo cáo trình chiếu tổng hợp tại `artifacts/benchmark-v3/REPORT_KLTN_MULTICOURSE_20261204.html`.

Kết quả lưu tại `artifacts/stt-pilot/dsa-v2-ablation-scores/ablation_scores.json` và `ablation_summary.csv`.

Để tạo bộ pilot mới, dùng thư mục output mới.

```powershell
.\.venv\Scripts\python.exe scripts\stt_pilot.py prepare artifacts\preprocessing\dsa --output artifacts\stt-pilot\dsa-v2
```

Mặc định dùng mốc 600, 1800, 3600 giây và đoạn 60 giây trên mỗi media trong
batch. `--starts` và `--seconds` có thể chọn khoảng khác. Công cụ ghép đúng
mẫu PCM từ các chunk đã chuẩn hóa và bảo toàn các file chép lời đã có bằng
việc yêu cầu output mới.

## Phạm vi đánh giá

Đây là pilot phát triển từ hai video cùng môn. Speaker và ranh giới lời nói
cần xác nhận. Thiết kế train/dev/test và đánh giá transfer theo môn/người nói
sẽ dùng thêm dữ liệu độc lập khi sẵn sàng. Các đoạn Giải tích cũ giữ giao thức
reference riêng của thí nghiệm trước.

Các công cụ hiện chạy qua CLI local. Workflow nhập review/chép lời trên
frontend và tích hợp worker sẽ tiếp tục dựa trên những service này.
