# Hướng dẫn Chạy Demo Ứng dụng (Local Offline CPU)

Tài liệu này hướng dẫn khởi động nhanh toàn bộ ứng dụng web (**Next.js + FastAPI + ZipEnhancer ONNX + Zipformer-VI-30M ONNX**) trên máy Windows để demo trực tiếp cho môn Dự án.

---

## 1. Kiểm tra trước buổi Demo (chạy 1 lần)
Đảm bảo 3 checkpoint ONNX đã nằm sẵn trong `artifacts/models/` (không cần internet khi demo):
- `artifacts/models/zipenhancer-onnx/zipenhancer.onnx`
- `artifacts/models/zipformer-vi-30m-int8/encoder.int8.onnx`
- `artifacts/models/zipformer-streaming-multilingual/`

Nếu cần kiểm tra lại toàn bộ kiểm thử tự động:
```powershell
# Backend tests
$env:PYTHONPATH='backend'; $env:HF_HUB_OFFLINE='1'; $env:TRANSFORMERS_OFFLINE='1'
.\.venv\Scripts\python.exe -m pytest backend\tests\test_meeting_audio.py backend\tests\test_meeting_audio_api.py -q -p no:cacheprovider

# Frontend typecheck + unit tests + production build
Set-Location frontend
npm.cmd run typecheck; npm.cmd test; npm.cmd run build
```

---

## 2. Khởi động Ứng dụng (2 cửa sổ PowerShell)

### Cửa sổ 1 — Backend FastAPI (`http://127.0.0.1:8000`)
```powershell
cd C:\project\duan
$env:PYTHONPATH='backend'
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### Cửa sổ 2 — Frontend Next.js (`http://127.0.0.1:3000`)
```powershell
cd C:\project\duan\frontend
npm.cmd run start
# (hoặc npm.cmd run dev nếu muốn hot-reload)
```

*(Tùy chọn: Nếu muốn demo thêm luồng tải video/tạo bộ câu hỏi chạy nền ở tab Bài giảng, mở thêm cửa sổ 3 chạy `.\.venv\Scripts\python.exe -m app.worker` với `$env:PYTHONPATH='backend'`.)*

---

## 3. Kịch bản Demo 5 Phút tại 1 Địa chỉ Duy nhất (`http://127.0.0.1:3000`)

1. **Đăng nhập (`30 giây`):**
   - Mở `http://127.0.0.1:3000` và đăng nhập bằng tài khoản cục bộ (nếu cần tạo nhanh tài khoản admin mới trên máy local: `$env:PYTHONPATH='backend'; .\.venv\Scripts\python.exe -m app.auth create-user --email admin@local.test --role admin`).
   - Giới thiệu nhanh giao diện tổng quan quản lý bài giảng/cuộc họp (thu âm tab trình duyệt, quản lý bản ghi, bản chép lời, kiểm duyệt câu hỏi).

2. **Chuyển sang tab `Phòng họp & Âm thanh` (`2 phút` — Trọng tâm Demo):**
   - Kiểm tra 2 nhãn xanh ở góc trên bên phải: **`ZipEnhancer ONNX: Sẵn sàng`** và **`Zipformer-VI-30M: Sẵn sàng`** (100% offline CPU).
   - **Demo Cảnh báo Nói bé Trực tiếp (`250ms`):**
     - Bấm **`Bắt đầu Thu & Giám sát Micro`**.
     - Nói 1 câu bình thường sát micro (`~0,5m`) → thanh mức âm lượng xanh, trạng thái **`Âm lượng giọng nói đạt chuẩn rõ nét`**.
     - Giữ im lặng 2 giây → xác nhận **không báo sai trên khoảng lặng**.
     - Lùi ra xa (`2–4m`) hoặc nói nhỏ → thanh chuyển **vàng/đỏ**, hiển thị cảnh báo **`WARNING / CRITICAL`** cùng mức tụt `dB` và `SNR` theo thời gian thực.
     - Bấm **`Dừng & Chạy Tăng cường + Zipformer`** → nghe đối chứng **Bản Gốc** vs **Sau ZipEnhancer + Adaptive AGC**, xem chỉ số `SNR` tăng và bản chép lời `Zipformer-VI-30M`.

3. **Demo 1 Chạm với Mẫu Phòng họp Chuẩn hóa (`1 phút` — Dự phòng khi phòng thi ồn/mic yếu):**
   - Ở khung **`Mẫu Demo Phòng họp Có sẵn`**, bấm **`Phiên họp đa người nói (0.5m xen 4.0m)`** hoặc **`Mẫu xa micro 4.0m (FLEURS-vi)`**.
   - Chỉ ra danh sách **timeline cảnh báo nói bé tự động** (hiển thị chính xác từng mốc giây `7.25s–8.50s`, `13.75s–18.00s`...) và cho hội đồng nghe trực tiếp sự khác biệt A/B.

4. **Trình bày Số liệu Thực nghiệm Định lượng (`1,5 phút`):**
   - Bấm **`Xem bảng đối chứng 0.5m / 2m / 4m`** ngay ở Mục 4 trên trang (hoặc mở báo cáo HTML đầy đủ tại `artifacts/meeting-audio-benchmark/REPORT_MEETING_AUDIO_ZIPFORMER.html`):
     - Clean Studio Baseline (`30` câu FLEURS-vi): Offline Zipformer **WER = 3,97%**.
     - Khoảng cách `0.5m → 4.0m` làm Offline WER tăng **12,9 lần** (`4,45% → 57,23%`).
     - `ZipEnhancer + Adaptive AGC` tăng **`STOI` +37% tương đối** ở `4.0m` (`0,351 → 0,481`), tăng `SNR` trung bình 5 phiên họp từ **`13,3 → 47,6 dB`**, và bộ cảnh báo đạt **`Window Recall = 96,67%`**, **báo sai khoảng lặng `0,00%`**.
