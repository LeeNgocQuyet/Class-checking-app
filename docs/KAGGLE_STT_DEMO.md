# Demo PhoWhisper cho báo cáo ngày 06/11/2026

Muốn chạy **toàn bộ video bằng PhoWhisper-medium**, dùng version 2 đã lưu của
notebook Medium31 và làm theo [KAGGLE_MEDIUM_FULL_VIDEO.md](KAGGLE_MEDIUM_FULL_VIDEO.md).
Tài liệu bên dưới vẫn mô tả demo PhoWhisper-base 60 giây trước đó.

Chuẩn bị ngày 05/11/2026, giờ Việt Nam. Phạm vi: chạy notebook trên Kaggle GPU
T4; chưa nối website với Kaggle, chưa triển khai model lên Azure.

**Cập nhật chất lượng 05/11/2026:** người dùng phản hồi transcript hiện tại sai
nội dung khoảng 70% khi nghe WAV. Đã có ground truth riêng cho 0–31 giây và chấm
đối chứng: [STT_REFERENCE31_EVALUATION.md](STT_REFERENCE31_EVALUATION.md); chưa có
reference cho toàn bộ 60 giây. Kết quả
v1/v2 chỉ phù hợp minh họa pipeline và giới hạn hiện tại, chưa dùng để khẳng
định chất lượng nhận dạng đạt yêu cầu. Ưu tiên chẩn đoán audio/giải mã và đối
chiếu bản chép chuẩn trước khi giới thiệu đây là demo STT đã hoàn thiện.

## Mở đúng notebook

- Demo mới, riêng tư: <https://www.kaggle.com/code/quyetlengoc/kltn-stt-phowhisper-demo-20261106>
- Input mới, riêng tư: <https://www.kaggle.com/datasets/quyetlengoc/kltn-phowhisper-demo-input>
- Nguồn local: `notebooks/phowhisper-demo/phowhisper-demo.ipynb`.
- Baseline gốc giữ nguyên: `quyetlengoc/kltn-stt-phowhisper-baseline`.

Dataset demo chỉ chứa WAV mono 16 kHz dài 60 giây và manifest, không tải toàn bộ
video/PDF. Đoạn được cắt từ giây 30 đến 90 của video
`data/Giải-tích-1-Chương-2-Bài-1-Đạo-hàm-P2_002_720p.mp4` do người dùng cung cấp.
`source_manifest.json` ghi tên/hash video gốc và hash đoạn WAV. Đây là lời giảng
thật; chưa có transcript ground truth để đánh giá độ chính xác.

## Chuẩn bị trước giờ báo cáo

1. Đăng nhập đúng tài khoản Kaggle và mở notebook **demo**, chọn Edit.
2. Settings: GPU T4, Internet On. Kiểm tra input có
   `quyetlengoc/kltn-phowhisper-demo-input` và `lecture_demo_60s.wav`.
3. Chạy lần lượt các cell cài thư viện, cấu hình, chuẩn bị audio, tải model,
   inference. Cell môi trường phải báo GPU T4 và `device=cuda:0`.
   `VERIFY_RERUN=True` mặc định gọi inference lần thứ hai để kiểm chứng không
   cần sửa đường dẫn hay tải lại model. Khi trình diễn chỉ cần chạy lại cell 4.
4. Nghe audio, đọc transcript và kiểm tra lỗi thực tế. Có transcript không đồng
   nghĩa nhận dạng chính xác; không tự sửa rồi gọi đó là output nguyên bản.
5. Tải thư mục kết quả của một lần chạy thành công gồm `report.html`,
   `result.json`, `transcript.txt`, `demo_audio.wav`. Mở HTML và phát WAV ở local
   trước khi báo cáo. Giữ các file cùng thư mục để liên kết audio hoạt động.
6. Giữ session GPU đang sẵn sàng ngay trước lúc trình diễn, theo dõi trạng thái
   và quota hiển thị trong Kaggle. Không phụ thuộc vào việc session luôn tồn tại.

Không cần khởi động frontend/backend cho phương án trình diễn này. Chưa có
chức năng gửi file từ website đến Kaggle.

## Trình diễn khoảng 3 phút

1. **30 giây:** Nêu mục tiêu nghiên cứu STT tiếng Việt trong bài giảng chuyên
   ngành. PhoWhisper-base là model pretrained đầu tiên, chưa phải model tốt nhất.
2. **30 giây:** Cho xem input thật, provenance, cấu hình mono 16 kHz và GPU T4;
   phát một phần audio để người xem nghe nguồn.
3. **Khoảng 1 phút:** Khi model đã tải, chỉ chạy lại cell `latest_result = run_demo()`.
   Cell thực sự gọi model, không dùng cache transcript. Thời gian chờ thực tế
   phụ thuộc môi trường; không hứa thời gian bằng baseline lịch sử.
4. **30 giây:** Cho xem transcript, inference seconds và RTF. Chỉ ra một vài
   chỗ cần kiểm tra thủ công, nếu có. Tách thời gian tải model khỏi inference.
5. **30 giây:** Nêu bước tiếp theo: ground truth, so sánh pretrained models trên
   cùng dữ liệu, rồi đánh giá tác động của thuật ngữ tự trích xuất từ PDF.

Nếu muốn chọn file khác: Add Input dataset chứa audio/video thật, đổi đúng
`INPUT_FILENAME`, `START_SECONDS`, `DURATION_SECONDS` rồi chạy lại cell chuẩn bị
audio. Đoạn demo giới hạn 180 giây; khuyến nghị 30–60 giây để trình diễn. Sau
khi đổi model/revision/checkpoint, chạy lại cell tải model. Restart session khi
đổi chế độ offline hoặc cần giải phóng VRAM.

## Các số đo có ý nghĩa gì?

- Model: `vinai/PhoWhisper-base`, revision
  `7ebdb9e88f5cc5271fb88f4d642c82ff9388650e`, FP16, GPU 0.
- Giữ cửa sổ 25 giây từ baseline. Không thêm prompt thuật ngữ, fine-tuning hoặc
  bước hiệu chỉnh transcript.
- `audio_duration_seconds`: số mẫu thực tế / 16000.
- `audio_prepare_seconds`: FFmpeg và đọc audio; không gồm truyền dữ liệu.
- `model_load_seconds_this_session`: tải/khởi tạo model trong session hiện tại.
- `inference_seconds`: wall time quanh lời gọi pipeline, đồng bộ CUDA trước và
  sau; không gồm tải model, chuẩn bị audio, cài thư viện hay upload.
- `rtf = inference_seconds / audio_duration_seconds`.
- `inference_call_index_this_session`: phân biệt lần gọi đầu và lần chạy lại
  trong cùng session. Các lần chạy lại không lấy transcript từ cache.
- Mỗi lần chạy có thư mục riêng, hash input và môi trường được lưu trong JSON.
  Lỗi được ghi riêng và không được chuyển thành kết quả thành công.
- Baseline lịch sử: audio 120 giây, 15,25 giây inference, RTF 0,127. Input demo
  mới khác nên không dùng chênh lệch tốc độ làm kết luận cải thiện chất lượng.
- WER/CER để `null` vì chưa có ground truth; chưa đánh giá khả năng nhận dạng
  thuật ngữ hay kết luận model nào chính xác hơn.

## Dự phòng

| Sự cố | Cách xử lý |
|---|---|
| Kaggle hết GPU/quota hoặc không mở được | Mở `report.html` và WAV đã tải từ lần chạy thật; nói rõ là kết quả đã lưu, không phải inference trực tiếp |
| Internet lỗi nhưng model vẫn nằm trong session | Chạy lại cell inference; không chạy lại pip hoặc tải model |
| Session mới và không tải được checkpoint | Nếu đã chuẩn bị checkpoint local đầy đủ, gắn bằng Add Input, đặt `LOCAL_MODEL_DIR`, bật `OFFLINE_MODEL`, restart rồi chạy lại; nếu chưa chuẩn bị dùng báo cáo đã lưu |
| CUDA không khả dụng hoặc GPU không phải T4 | Chọn lại accelerator và restart session; notebook không tự chuyển sang CPU |
| Thiếu VRAM | Restart session, chỉ tải một model; chọn đoạn 30 giây; nếu tiếp tục lỗi dùng kết quả đã lưu |
| Không tìm thấy file hoặc nhiều file trùng tên | Kiểm tra Add Input, đặt tên duy nhất và sửa `INPUT_FILENAME` |
| Video không có âm thanh hoặc điểm cắt vượt cuối file | Chọn file có audio, sửa điểm bắt đầu, nghe thử sau khi chuẩn hóa |
| Transcript sai hoặc rỗng | Kiểm tra nguồn, báo đúng lỗi/giới hạn; không thay bằng transcript giả |
| Cài dependencies lỗi | Thử lại khi có Internet; nếu phải restart thì chạy lại từ đầu; giữ sẵn bản kết quả đã tải |

`SAVE_CHECKPOINT=True` ở cấu hình cho phép cell cuối xuất model và processor
vào output (khoảng 300 MB). Đây là tùy chọn chuẩn bị checkpoint; **không đồng
nghĩa đã nghiệm thu offline**. Session mới vẫn cần đúng dependencies hoặc wheel
offline đã chuẩn bị riêng. Khi Kaggle toàn bộ không truy cập được, checkpoint
trong Kaggle cũng không thay thế được bản dự phòng đã tải về máy.

## CLI Windows

Trong phiên hiện tại, Kaggle CLI có ở đường dẫn bên dưới, chưa nằm trong PATH.
Không cần đọc hoặc chép file xác thực vào dự án.

```powershell
Set-Location C:\project\duan
$kaggleExe = 'C:\Users\lengo\AppData\Roaming\Python\Python314\Scripts\kaggle.exe'
& $kaggleExe kernels status quyetlengoc/kltn-stt-phowhisper-demo-20261106
& $kaggleExe kernels output quyetlengoc/kltn-stt-phowhisper-demo-20261106 -p artifacts\kaggle-demo\download
```

Tải source mới nhất về thư mục riêng, không ghi đè bản local:

```powershell
& $kaggleExe kernels pull quyetlengoc/kltn-stt-phowhisper-demo-20261106 -p artifacts\kaggle-demo\pulled -m
```

Chỉ khi thực sự muốn gửi **phiên bản demo mới và chạy lại**:

```powershell
Push-Location C:\project\duan\notebooks\phowhisper-demo
& $kaggleExe kernels push -p . --accelerator NvidiaTeslaT4 -t 1200
Pop-Location
```

Kiểm tra `kernel-metadata.json` trỏ tới slug **demo**, không phải baseline.
`push` sẽ tạo version mới và chạy; không dùng lệnh này chỉ để tải kết quả.
Dùng `-p .` từ thư mục upload tránh lỗi xử lý dấu `/` trên Windows của CLI hiện có.

Sinh lại notebook từ source template và kiểm tra cú pháp các cell:

```powershell
python scripts/build_phowhisper_demo.py
python scripts/build_phowhisper_demo.py --check
python scripts/verify_phowhisper_demo.py artifacts/kaggle-demo/run-v2 --input data/kaggle-demo-input/lecture_demo_60s.wav
```

Lệnh sinh sẽ ghi đè **bản demo local** bằng template, không chạy inference, không
upload Kaggle và không sửa hai notebook baseline. Muốn giữ các chỉnh sửa bằng
Kaggle UI, pull vào thư mục riêng rồi đối chiếu trước khi sinh lại.

## Kiến trúc sau buổi báo cáo

Giữ ứng dụng frontend/backend hiện có. Azure B2als_v2 phục vụ web, API, lưu dữ
liệu và điều phối job; STT inference service chạy độc lập trên môi trường phù
hợp, có thể là VM GPU riêng. Adapter infrastructure thực hiện
`SpeechToTextProvider` hiện có để service nghiệp vụ không phụ thuộc model.
Kaggle dành cho nghiên cứu, benchmark và fine-tuning; không coi notebook là
API trực tuyến thường trực. Document Processing và trích xuất thuật ngữ vẫn
độc lập với inference/fine-tuning. Chưa thực hiện các tích hợp này trong demo.

Trạng thái nghiệm thu thực tế và số đo: xem `docs/KAGGLE_STT_VALIDATION.md`.
