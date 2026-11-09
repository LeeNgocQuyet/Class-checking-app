# Nghiên cứu hiệu chỉnh STT có bằng chứng

Cập nhật ngày 10/11/2026, giờ Việt Nam. Đã có công cụ tiền xử lý, review tài
liệu, chuẩn bị reference audio và so sánh ứng viên thuật ngữ. Chất lượng
correction sẽ được đánh giá sau khi có reference và nhãn review.

Bổ sung ngày 09/11/2026. Đã có module tiền xử lý media/PDF/HTML và CLI, dùng
lại MediaProcessor. Đã chạy hai video DSA toàn bộ, bốn PDF và hai URL Princeton,
sau đó kiểm tra lại offline với 8/8 cache hit. Có 21 trang PDF cần review.
Xem [hướng dẫn và kết quả tiền xử lý](DATA_PREPROCESSING.md).

Lượt bổ sung đã chạy OCR thật bằng Tesseract 5.5.3 với checkpoint Việt–Anh và
ghi hash model vào cache. Bộ đối chiếu HTML/CSV/JSON có 21 trang chờ review,
giữ text native, text OCR và ảnh trang. Có cờ khác biệt token số, cùng kiểm tra
hash nguồn trước khi xuất. Công cụ nhập nhãn đã kiểm tra source ID, revision
và nội dung đối chiếu, sau đó lưu quyết định vào revision riêng.

Bổ sung ngày 10/11/2026. Đã tạo sáu đoạn WAV thật, mỗi đoạn 60 giây từ hai
video DSA, cùng file reference trống và trạng thái chờ xác nhận. Mốc cắt cố
định cần nghe kiểm tra ranh giới lời nói. Quy trình và lệnh nhập quyết định
nằm trong [hướng dẫn review và pilot](REVIEW_AND_STT_PILOT.md).

TF-IDF và KeyBERT pretrained đã chạy trên cùng 11.804 ứng viên tự sinh từ
tài liệu, loại 21 đơn vị chờ review. Checkpoint multilingual được pin revision,
kiểm hash và chạy lại offline trên CPU. Bảng xếp hạng giữ file/URL, trang/đề mục
và vị trí text. Cần nhãn để đánh giá chất lượng thuật ngữ, reference để đo
WER/CER và thí nghiệm correction. Xem [phương pháp và kết quả trích xuất](TERMINOLOGY_EXTRACTION.md).

Người dùng đã xác nhận các nhận xét tài liệu là đại diện cho những nhóm lỗi
lặp lại. Codex đã đối chiếu thêm 13 trang và cập nhật snapshot feedback-v3.
Hiện có hai trang danh sách đã chuẩn hóa và 19 trang cần xử lý hình. Đây là
phần việc kỹ thuật tiếp theo. Đầu vào cần người dùng bổ sung trước mắt là
reference cho sáu đoạn audio pilot.

## Phương pháp chung, không phụ thuộc danh sách lỗi của một môn

Mục tiêu là **hiệu chỉnh có chọn lọc bằng audio và ngữ cảnh tự truy hồi**, trước
hết trong phạm vi bài giảng tiếng Việt/có thuật ngữ Anh–Việt. Cùng một pipeline,
model và quy tắc ra quyết định được dùng cho các môn; chỉ audio và tài liệu đầu
vào thay đổi. Không lấy các cặp lỗi Giải tích làm thuật toán.

### Đầu vào và đầu ra

- Đầu vào: audio, hypothesis raw của ASR, câu trước/sau và tài liệu liên quan
  nếu được cung cấp. Decoder scores/N-best chỉ dùng khi adapter lấy được thật.
- Đầu ra: raw bất biến; các span nghi vấn; ứng viên/lý do/evidence; đề xuất hoặc
  quyết định giữ nguyên. Bản sửa ASR và bản hiệu đính nội dung được lưu riêng.
- Reference chỉ phục vụ gán nhãn/đánh giá. Không phải đầu vào của pipeline chạy thật.

### Quy trình thống nhất giữa các môn

1. **Nhận dạng và giữ bằng chứng:** STT tạo raw; lấy các phương án giải mã và
   điểm từ/audio alignment nếu có. Không tạo giả confidence hay thời gian từng từ.
2. **Xây ngữ cảnh động:** chia PDF/slide theo đoạn có file/trang; tự tạo ứng viên
   thuật ngữ và xếp hạng bằng TF-IDF hoặc KeyBERT pretrained. Truy hồi phần liên
   quan từng đoạn bài giảng thay vì nhét toàn bộ thuật ngữ của môn vào prompt.
3. **Sinh phương án cho vùng nghi vấn:** kết hợp phương án ASR, ứng viên trong
   ngữ cảnh truy hồi và biến thể gần âm/chữ theo tiếng Việt. **Giữ nguyên bản
   gốc luôn là một phương án.** Không cần biết trước cặp từ sai/đúng của từng môn.
4. **Xếp hạng và kiểm tra chéo:** xét mức khớp với audio, độ gần âm, ngữ cảnh câu,
   sự hỗ trợ của nguồn và chi phí sửa. Gần âm hoặc hợp tài liệu riêng lẻ chưa đủ.
   Điểm tổng hợp là điểm xếp hạng; trọng số/ngưỡng học hoặc chọn bằng dev set,
   không tự coi là xác suất sửa đúng đã được hiệu chuẩn.
5. **Quyết định có chọn lọc:** chỉ đề xuất khi có đủ bằng chứng và phân biệt được
   với phương án cạnh tranh; ngược lại giữ nguyên/đưa review. Bản đầu cần xác
   nhận của người dùng. Chưa tự động sửa công thức, phủ định hoặc kiến thức.
6. **Phân nhánh hiệu đính kiến thức:** nếu audio hỗ trợ raw nhưng tài liệu/ngữ
   cảnh có mâu thuẫn, giữ raw và gắn cờ nghi vấn người giảng nói nhầm. Đây là bài
   toán riêng, không ép transcript khác audio để làm đẹp WER.

### Những gì được cố định và những gì thay đổi theo bài

| Thành phần chung | Dữ liệu động theo bài giảng |
|---|---|
| Adapter STT, model/phiên bản đang so sánh | Audio và các hypothesis thực tế |
| Bộ sinh/xếp hạng ứng viên tự động | Từ/cụm được trích từ tài liệu mới |
| Bộ biểu diễn âm vị/đa ngôn ngữ đã chọn | Câu trước/sau và đoạn PDF/slide truy hồi |
| Ngưỡng đề xuất/abstain chọn trên dev | Evidence file/trang/audio của từng đề xuất |
| Workflow giữ raw, kiểm revision và review | Quyết định kiểm duyệt của từng trường hợp |

Không có tài liệu thì dùng nhánh audio + ngữ cảnh ngôn ngữ chung với mức kiểm
duyệt tương ứng; không giả nguồn môn học. Tài liệu tiếng Anh cần bước mapping
Anh–Việt tự động được đánh giá và có evidence, không thay bằng bảng dịch tự
viết cho một môn. Nếu không đủ mapping, ghi thiếu evidence và giảm coverage.

### Cách chứng minh khả năng tổng quát

- Có dữ liệu/reference từ nhiều môn và người nói. Giữ riêng một môn/video/người
  nói chưa dùng ở bước phát triển để kiểm tra transfer; không tách các chunk cùng
  video vào cả dev và test. Một môn giữ lại là phép thử leave-one-course-out khi
  dữ liệu đủ, không phải điều đã thực hiện trên bộ hiện tại.
- Giữ cùng STT, audio test, normalizer và giao thức khi so sánh: raw ASR; correction
  bằng ngữ cảnh chung; thêm TF-IDF; thay bằng KeyBERT trên cùng ứng viên; thêm
  acoustic evidence. Không thay model ASR đồng thời rồi quy hết lợi ích cho correction.
- Test cả tài liệu đúng, không có tài liệu và tài liệu gây nhiễu/không liên quan.
  Test câu vốn đúng, từ chuyên ngành mới và ví dụ người giảng cố ý nói/nhắc một
  phương án sai. Đo sửa nhầm và abstention, không chỉ WER giảm ở vài từ quen.
- Đánh giá WER/CER, lỗi thuật ngữ và độ chính xác đề xuất theo từng môn và tổng
  thể; đánh giá nhãn nghi vấn người giảng nói nhầm riêng. Không tuyên bố tốt cho
  mọi môn từ một mẫu Giải tích.

Đây là thiết kế phương pháp cần triển khai/kiểm chứng. Công cụ phân tích đã
viết bên dưới chỉ hỗ trợ xây dữ liệu và nghiên cứu đặc trưng, không thay thế
pipeline correction. Chưa có kết quả chứng minh transfer đa môn.

## Ca chẩn đoán hiện có và bằng chứng (không phải luật sửa)

- Nguồn là video Giải tích trong `data/`, khoảng 19 phút 32,77 giây.
- Đã có reference người dùng cung cấp cho 31 giây của WAV demo, tương ứng giây
  **30–61 của video gốc**. Không tự tạo timestamp từ cho các lỗi trong phạm vi này.
- Phân tích output thật `H_medium25_vi`: 29 phép thay, 15 phép bỏ và 6 phép thêm
  trên 133 token; WER vẫn là 37,59%. Đây là kết quả cũ, chưa có cải thiện mới.
- Tạo **44 dòng cần review**, không phải 44 phép edit: các phần thêm/bỏ liên
  tiếp có thể được nhóm thành một span. Cặp `hàng` → `hàm` xuất hiện 6 lần trong
  alignment. Các cặp `v`/`vê`, `k`/`ca` có thể có khác biệt cách viết, cần tách
  khỏi lỗi nội dung khi gán nhãn; không tự loại chúng để làm giảm WER.
- `mũ` → `vũ` do người dùng nêu, chưa định vị được occurrence có timestamp và
  output tương ứng trong dữ liệu đã chấm. Không đưa nó vào thống kê như đã xác nhận.
- CLI ngày 07/11 báo notebook Medium31 `COMPLETE` nhưng không liệt kê output.
  Điều đó chưa đủ để xác nhận inference toàn video hoặc xác nhận không từng
  chạy trong editor. Chưa có artifact mới toàn video để đánh giá trong phiên này.
- Output TF-IDF lưu trong notebook tài liệu chủ yếu có ứng viên tiếng Anh như
  `product rule`, `quotient rule`, `power rule`, kèm file/trang. Chưa có mapping
  Anh–Việt đã xác minh để dùng chúng làm nguồn từ tiếng Việt cho correction.

## Hai bài toán phải phân biệt

| Tình huống được nghe/xác minh | Loại xử lý |
|---|---|
| Audio nói đúng thuật ngữ, ASR ghi sai | Đề xuất sửa lỗi ASR, giữ bản raw và bằng chứng audio |
| Audio và raw đều đúng với lời nói, nhưng lời nói có vẻ nhầm kiến thức/thuật ngữ | Gắn cờ nghi vấn người giảng nói nhầm; đề xuất một bản hiệu đính nội dung riêng |
| Audio không rõ, tài liệu không đủ hoặc ngữ cảnh mơ hồ | Giữ nguyên, yêu cầu review; không ép chọn một từ |
| Khác cách viết ký hiệu, tên chữ cái hoặc cách diễn đạt hợp lệ | Gán nhãn formatting/paraphrase phù hợp; không tự coi là lỗi kiến thức |
| Người giảng cố ý nêu ví dụ sai, phủ định hoặc trích lời người khác | Giữ ý nghĩa của câu, không sửa từ khóa đơn lẻ trái ngữ cảnh |

Text sai so với PDF không tự chứng minh người giảng nói nhầm hoặc không chủ
đích. Cần audio, câu trước/sau và review; hệ thống không suy ra ý định của người nói.
WER/CER ASR chấm theo lời nói thực tế. Bản hiệu đính kiến thức có reference và
đánh giá riêng; không sửa ground truth âm thầm để ưu ái một phương pháp.

## Đặc trưng cần khảo sát

| Nhóm | Cách dùng dự kiến | Tình trạng |
|---|---|---|
| Chữ/âm tiết | Khoảng cách chỉnh sửa, độ dài, phần chữ chung, dấu thanh, số token | Đã xuất đặc trưng chữ và dấu; chưa coi là khoảng cách âm vị |
| Âm vị | So sánh âm đầu, vần/âm cuối, thanh điệu; xét biến thể phương ngữ | Cần chọn/kiểm tra G2P hoặc bộ biểu diễn âm vị; chưa có trong code |
| Ngữ cảnh ngôn ngữ | Cụm trước/sau, cú pháp, phủ định, mức phù hợp ngữ nghĩa của từng ứng viên | Đã xuất context ±5 token để review; chưa có scorer pretrained |
| Ngữ cảnh môn học | Thuật ngữ tự trích PDF/slide, file/trang, định nghĩa và vùng tài liệu liên quan | Có notebook TF-IDF; cần module hóa, KeyBERT và kiểm tra ngôn ngữ nguồn |
| Âm học/ASR | Word/segment alignment, log probability nếu adapter có, âm lượng/nhiễu, bất đồng giữa các lượt/model | Bản hiện tại chưa có word confidence/timestamp đủ dùng; không tạo số giả |
| Diễn ngôn | Lặp lại, tự đính chính, ngập ngừng, câu trước/sau | Cần gán nhãn từ audio; không suy luận chỉ từ một từ |

Ví dụ `hàm`/`hàng`, `mũ`/`vũ` là các trường hợp gần âm cần khảo sát; không mặc
định là đồng âm hoàn toàn. Đặc trưng chữ chỉ là một tín hiệu. Cùng dấu thanh,
gần chính tả hoặc xuất hiện nhiều lần không có nghĩa là cùng nghĩa hay cần sửa.
Confidence do decoder trả về nếu có cũng không tự trở thành xác suất sửa đúng.

## Pipeline đề xuất

1. **Giữ raw:** lưu audio/model/revision và transcript raw bất biến.
2. **Tạo ứng viên tự động:** đọc tài liệu với provenance; dùng cùng tập ứng viên
   cho TF-IDF và KeyBERT pretrained multilingual để so sánh xếp hạng. Từ tiếng
   Anh không tự trở thành thuật ngữ Việt; mapping phải có nguồn và đánh giá riêng.
3. **Phát hiện vùng nghi vấn:** kết hợp độ gần chữ/âm, ngữ cảnh và dữ liệu ASR;
   không có đủ evidence thì abstain. Không dùng reference đánh giá làm từ điển,
   initial prompt hoặc đầu vào correction khi đo test.
4. **Xếp hạng ứng viên:** so sánh nhiều phương án, khoảng cách với phương án thứ
   hai và mức hỗ trợ của nguồn. Trọng số/ngưỡng chọn trên dev set, chưa gán các
   hệ số tùy ý thành confidence đã được kiểm chứng.
5. **Review:** hiển thị raw, đề xuất, lý do, đoạn audio đúng phạm vi và file/trang.
   Mặc định cần xác nhận. Giữ riêng `asr_corrected` và `content_edited`.
6. **Đánh giá trước/sau:** chỉ công bố cải thiện sau khi đo, đồng thời đo sửa nhầm.

Không viết bảng thay toàn cục `đạo hàng → đạo hàm`, `vũ → mũ` trong production.
Các cặp người dùng nêu được phép dùng làm trường hợp đánh giá, không phải danh
sách thuật ngữ cho extractor. Nếu PDF không có ứng viên Việt hoặc mapping đáng
tin, hệ thống phải ghi thiếu evidence thay vì giả danh sách thuật ngữ đã trích xuất.

## Tái sử dụng và kiến trúc

Giữ `SpeechToTextProvider`, notebook medium và pipeline audio/checkpoint hiện
có. Document Processing, Terminology và Correction độc lập với inference và
fine-tuning. Chưa nối correction vào frontend/backend hoặc deploy Azure.

Các module dự kiến khi triển khai workflow:

```text
document_processing/   # page text/OCR + nguồn
terminology/           # TF-IDF, KeyBERT, mapping có nguồn
correction/
  domain.py            # Evidence, Suggestion, ReviewDecision
  features.py          # đặc trưng có thể tính ở inference
  candidates.py        # ứng viên từ nguồn tự trích
  services.py          # xếp hạng, abstain, review/revision
  infrastructure/      # pretrained embeddings/G2P/ASR adapters
evaluation/            # WER/CER, correction, lỗi thuật ngữ và sửa nhầm
```

Khi nối backend: service kiểm tra transcript hash/revision, span còn khớp raw,
source ID/file/page hợp lệ và quyết định review. Routes chỉ validate transport.
Không áp đề xuất cũ lên transcript mới. Nếu nội dung nguồn dùng sinh quiz thay
đổi, phải kiểm tra lại revision/nguồn và phê duyệt; giữ auth hiện có.

## Dữ liệu và đánh giá

- Nhãn review: `asr_error`, `suspected_speaker_error`, `both`, `uncertain`,
  `formatting_difference`, `reference_error`; có cờ đã nghe audio và evidence.
  Chưa có nhãn cause tự động trong dữ liệu vừa xuất.
- Cần cả đoạn có lỗi và đoạn đúng để đo sửa nhầm; mẫu 31 giây hiện chỉ là dev.
  Tách train/dev/test theo video/người nói khi có đủ dữ liệu, không trộn các
  chunk cùng một video giữa các split rồi nhận là test độc lập.
- WER/CER theo raw speech và cùng normalizer; lỗi thuật ngữ/formula có nhãn
  kiểm duyệt riêng. Đo precision/recall của đề xuất sửa, tỷ lệ sửa nhầm đoạn
  vốn đúng, coverage/abstention và latency. Bài toán nghi vấn người giảng nói
  nhầm cần nhãn và đánh giá riêng, không gom vào WER ASR.
- Thử ablation: raw ASR; ứng viên + gần chữ/âm; thêm document context; thêm
  semantic context; thêm acoustic evidence. Mỗi cấu hình dùng cùng test set.
- Chưa fine-tune từ vài ví dụ; ưu tiên pretrained/frozen models và pipeline có
  thể tải checkpoint để chạy offline. Chỉ fine-tune khi đủ dữ liệu và có lý do đo được.

## Đã bổ sung trong phiên này

`scripts/stt_error_features.py` và `scripts/analyze_stt_errors.py` phân tích
alignment thật, xuất context, đặc trưng chữ/dấu và mẫu review. Đây là công cụ
**dùng reference để phân tích lỗi**, không phải bộ sửa triển khai: đặc trưng
so với ground truth không được đem làm đầu vào inference như thể reference đã biết.

- [Error analysis JSON](../artifacts/stt-correction/20261107-medium31-review/error_analysis.json).
- [Dòng lỗi JSONL](../artifacts/stt-correction/20261107-medium31-review/errors.jsonl).
- [Bảng review CSV](../artifacts/stt-correction/20261107-medium31-review/review.csv).

```powershell
Set-Location C:\project\duan
.\.venv\Scripts\python.exe scripts\analyze_stt_errors.py artifacts\kaggle-demo\medium31-scores\scores.json --variant H_medium25_vi --source-manifest data\kaggle-demo-input\source_manifest.json --output-dir artifacts\stt-correction\medium31-review-new
.\.venv\Scripts\python.exe -m unittest discover -s scripts\tests -v
```

Không chạy đè lên folder đã có `review.csv`; công cụ từ chối để bảo toàn nhãn
người dùng. 20 test hiện đạt, gồm Unicode, dấu thanh, span/context, insert/delete,
không suy diễn nhãn nguyên nhân, không viết lại transcript và không ghi đè review.
Chưa có metrics sau correction, chưa xác nhận lỗi người giảng nói nhầm trên bộ này.

## Tài liệu định hướng

- [Improving Contextual Spelling Correction by External Acoustics Attention and Semantic Aware Data Augmentation](https://arxiv.org/abs/2302.11192): nghiên cứu đưa cả âm học và text/context vào sửa lỗi, lưu ý hạn chế của text-only và trường hợp bias phrase không thực sự được nói. Đây là cơ sở thiết kế, không phải bằng chứng hệ thống tiếng Việt hiện tại đã cải thiện.
- [SpellMapper](https://www.isca-archive.org/interspeech_2023/antonova23_interspeech.html): hướng tách truy hồi ứng viên và mô hình correction; khoảng cách chữ đơn thuần có giới hạn. Chưa tích hợp hay áp dụng số đo của bài báo cho KLTN này.
- [ViSpeechFormer](https://arxiv.org/abs/2602.10003): preprint về biểu diễn âm vị cho ASR tiếng Việt; chỉ dùng định hướng nghiên cứu, chưa kiểm chứng checkpoint/code hoặc thay model đang dùng.
