# Kiểm chứng thực thi và chất lượng demo Kaggle PhoWhisper

**07/11/2026 — bước nghiên cứu correction:** đã xuất phân tích lỗi và mẫu review
trên reference 31 giây; thấy cặp `hàng`/`hàm` 6 lần trong alignment medium.
Chưa tự sửa transcript, chưa đo cải thiện mới hoặc xác nhận lỗi nói nhầm của
người giảng. CLI chưa cung cấp artifact mới toàn video để đối chiếu. Xem
[STT_CORRECTION_RESEARCH_PLAN.md](STT_CORRECTION_RESEARCH_PLAN.md).

**Chuẩn bị mới 05/11/2026:** đã lưu version 2 của notebook
`kltn-phowhisper-medium31-20261105` để đọc toàn bộ MP4, dùng `--no-run`.
Chưa upload MP4 hay chạy inference toàn video. Version 1 vẫn giữ đối chứng
31 giây. Hướng dẫn upload/chạy: [KAGGLE_MEDIUM_FULL_VIDEO.md](KAGGLE_MEDIUM_FULL_VIDEO.md).

Ngày kiểm tra: **05/11/2026, giờ Việt Nam**. Phạm vi nghiệm thu là notebook
Kaggle riêng; không phải nghiệm thu website hoặc Azure VM.

**Trạng thái nội dung: CHƯA ĐẠT.** Ngày 05/11/2026, người dùng nghe đối chiếu
với WAV và báo transcript sai nội dung khoảng 70%. Đây là ước lượng thủ công
của người dùng, **chưa phải WER = 70%** vì chưa có bản chép chuẩn và phép đo.
`COMPLETE`, `status=succeeded` và artifact checks passed bên dưới chỉ xác nhận
thực thi, lưu file và truy vết nguồn; không xác nhận nội dung transcript đúng.
Demo STT chưa được coi là hoàn thiện về chất lượng nhận dạng.

Kiểm tra bổ sung: input và hai WAV output v2 giống hệt nhau theo từng mẫu PCM;
đúng 16 kHz, mono, 60 giây, peak 0,4685, RMS 0,04964, không có mẫu chạm ngưỡng
clipping 0,999. Các phép kiểm tra này chưa đánh giá độ nghe rõ, nhiễu hoặc
độ chính xác STT; chưa xác định được nguyên nhân của sai nội dung.

Đã chạy ba đối chứng giải mã, xem [KAGGLE_STT_DIAGNOSTICS.md](KAGGLE_STT_DIAGNOSTICS.md).
Chỉ định tiếng Việt chưa khắc phục lỗi; chưa có cấu hình thay thế được nghiệm
thu về chất lượng nội dung.

Đã nhận reference do người dùng cung cấp cho **0–31 giây** và xác nhận cách đọc
công thức. Kết quả chấm riêng: [STT_REFERENCE31_EVALUATION.md](STT_REFERENCE31_EVALUATION.md).
Điểm thấp nhất trong các đối chứng là medium pipeline WER 37,59% trên mẫu này,
vẫn chưa đủ để coi là demo có nội dung chính xác. Các mục nói chưa có ground
truth bên dưới mô tả output v1/v2 cho toàn đoạn 60 giây ở lần kiểm tra ban đầu.

## Kết quả đã xác nhận

Notebook: <https://www.kaggle.com/code/quyetlengoc/kltn-stt-phowhisper-demo-20261106>

- Kaggle CLI xác nhận cả version 1 và version 2 kết thúc với
  `KernelWorkerStatus.COMPLETE`.
- GPU từ `torch.cuda.get_device_name(0)`: **Tesla T4**. Session có hai GPU;
  pipeline chỉ dùng **cuda:0**, không có xử lý đa GPU.
- Model `vinai/PhoWhisper-base`, revision
  `7ebdb9e88f5cc5271fb88f4d642c82ff9388650e`, **FP16**.
- Python 3.13.16; PyTorch 2.11.0+cu130; CUDA 13.0; Transformers 5.22.1;
  Accelerate 1.15.0; Librosa 1.0.0; SoundFile 0.14.0; NumPy 2.1.3.
- Input là lời giảng thật, 60 giây, mono PCM 16-bit/16 kHz. Manifest và hash
  khớp với đoạn cắt từ video người dùng đưa vào `data/`.
- Các lần inference thực sự gọi pipeline; không thay bằng transcript mẫu.

| Version / lần gọi | Tải model trong session | Inference | RTF |
|---|---:|---:|---:|
| v1 / lần 1 | 6,0705 giây | 11,8100 giây | 0,196834 |
| v2 / lần 1 | 4,8320 giây | 9,9296 giây | 0,165493 |
| v2 / lần 2, dùng lại model | Không tải lại | 4,4485 giây | 0,074142 |

Thời gian tải model là thời gian quan sát của lần chạy đó, có thể chịu tác động
cache của môi trường; không phải cam kết thời gian download mới hoàn toàn.
Inference có đồng bộ CUDA trước/sau. RTF không gồm model load, pip, chuẩn hóa
audio, upload hoặc chờ session. Đây là kiểm tra demo, chưa phải benchmark thống kê.
Không dùng chênh lệch giữa các lần chạy để kết luận cải thiện chất lượng STT.

Mốc hoàn tất inference v2 từ artifact:

- Lần 1: `2026-11-04T19:54:07.077132+00:00`, tương ứng khoảng **02:54 ngày
  05/11/2026** tại Việt Nam; run `20261104T195357Z-d145d944`.
- Lần 2: `2026-11-04T19:54:11.660351+00:00`; run
  `20261104T195407Z-998294a1`.

## Transcript thực tế và giới hạn chất lượng

Toàn văn output nguyên bản:
[transcript.txt](../artifacts/kaggle-demo/demo-ready/run-1/transcript.txt).
Hai lần inference v2 cho transcript giống nhau.

Trích nguyên văn phần mở đầu:

> cái một là ngày tính nhất thì ngày tháng thuyền đã thẩm hoàn đã tháng thứ hai thứ nhất thuyền đảng khu trên v là chúng ta là khu phẩy vê trừ lỵ u vây vẩy chỉ cho vê bình

Output có nhiều cụm bất thường và có ký tự thay thế `U+FFFD` trong đoạn
`uống m� bê`. File TXT, JSON và HTML giữ nguyên kết quả, không sửa tay.
Điều này không chứng minh model nhận dạng đúng thuật ngữ đạo hàm. Chưa có ground
truth; `wer` và `cer` để null, chưa kết luận model nào tốt hơn.

Log có cảnh báo Transformers về `chunk_length_s` với seq2seq. Giữ cửa sổ 25 giây
để tái sử dụng pipeline baseline; đánh giá cơ chế chia đoạn và long-form decoding
là công việc nghiên cứu tiếp theo, không tự đổi cấu hình để làm đẹp kết quả demo.
Log version 2 được đọc dạng JSON: 80 record, không có traceback.

## Kiểm chứng chạy lại và artifact

`rerun_check.json` của v2 xác nhận:

- Cùng model object trong bộ nhớ, không tải model lại giữa hai inference.
- Cùng hash input và hash audio chuẩn hóa.
- Số thứ tự lời gọi tăng từ 1 lên 2; run ID khác nhau.
- Transcript giống nhau nhưng được tính lại, không đọc từ cache transcript.

Version 2 cũng là một lần Run All mới với cấu hình đường dẫn mặc định, không
chỉnh đường dẫn sau version 1. Chỉ thêm cell kiểm chứng chạy lại. Không phải đã
kiểm tra thao tác bấm nút trong Kaggle UI.

Đã tải output của cả hai version bằng Kaggle CLI. Mỗi run có `result.json`,
`transcript.txt`, `report.html`, `demo_audio.wav`; v2 có thêm `rerun_check.json` và
`environment.json`. WAV thực tế 1.920.078 byte, 60 giây; hash khớp JSON.
TXT khớp trường transcription; RTF khớp phép chia; HTML chứa đúng transcript đã
escape và chỉ tham chiếu WAV tương đối, không có tài nguyên Internet.

Script kiểm tra có thể chạy lại:

```powershell
Set-Location C:\project\duan
python scripts/build_phowhisper_demo.py --check
python scripts/verify_phowhisper_demo.py artifacts/kaggle-demo/run-v2 --input data/kaggle-demo-input/lecture_demo_60s.wav
```

Kết quả: artifact checks passed, 2 runs, 1 rerun check. Đã kiểm tra thêm input
rỗng, đường dẫn vượt thư mục và input không tồn tại: đều báo lỗi rõ ràng, không
tạo result thành công hoặc transcript giả. Đây là kiểm tra hàm input local,
không phải ba lần chạy GPU.

## Bộ dự phòng đã chuẩn bị

- [Mở trang bắt đầu](../artifacts/kaggle-demo/demo-ready/START_HERE.html).
- [ZIP dự phòng](../artifacts/kaggle-demo/phowhisper-demo-backup-20261106.zip).
- [Báo cáo lần 1](../artifacts/kaggle-demo/demo-ready/run-1/report.html).
- [Báo cáo lần 2](../artifacts/kaggle-demo/demo-ready/run-2/report.html).

ZIP chứa notebook demo, hướng dẫn, môi trường, kiểm chứng chạy lại và hai bộ
WAV/TXT/JSON/HTML. Đã kiểm tra CRC và liên kết file tương đối trong cấu trúc
artifact. Giải nén rồi mở `START_HERE.html`; không mở HTML trực tiếp trong ZIP.
Khi sử dụng, nói rõ đây là **kết quả thực nghiệm đã lưu**, không phải inference
trực tiếp.

**Giới hạn kiểm tra giao diện:** Computer Use native pipe và browser access
host đều không khả dụng trong phiên này. Chưa mở/render HTML hoặc nghe thử audio
bằng trình duyệt; đã kiểm tra cấu trúc HTML, file liên kết, encoding và WAV.
Người trình diễn cần mở HTML và thử phát WAV một lần trước buổi báo cáo.
Chưa xuất checkpoint, chưa nghiệm thu session offline, quota ngày báo cáo hoặc
khả năng Kaggle luôn có GPU.

## Bảo toàn source và phạm vi

- Baseline PhoWhisper tải lại từ Kaggle có SHA256 giống hệt bản đã tải ban đầu.
- Bốn file nguồn/metadata của hai notebook gốc trong checkout không đổi hash.
- Mọi push chỉ tới slug demo riêng. Không chạy lại, push hoặc sửa baseline gốc.
- Không sửa frontend/backend, auth, website đang phục vụ hoặc dịch vụ Azure.
- Thêm ignore cho `/data/` và `/artifacts/` để không đưa media/output vào Git.
- Không đọc file xác thực Kaggle hoặc ghi giá trị xác thực vào source.
- Chưa tạo commit hay thay đổi nhánh Git; giữ nguyên thay đổi tài liệu có sẵn.

Hướng dẫn trình diễn và dự phòng chi tiết: [KAGGLE_STT_DEMO.md](KAGGLE_STT_DEMO.md).
