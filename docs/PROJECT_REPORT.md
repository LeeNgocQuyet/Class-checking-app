# BÁO CÁO ĐỒ ÁN / DỰ ÁN CHUYÊN NGÀNH

**Tên đề tài đề xuất:**  
*Xây dựng ứng dụng web hỗ trợ theo dõi cuộc họp, tăng cường âm thanh đa cự ly, cảnh báo nói bé và chuyển lời nói thành văn bản tiếng Việt ngoại tuyến sử dụng ZipEnhancer và Zipformer*

*(Tiếng Anh: Developing an Offline Vietnamese Web Application for Meeting Monitoring, Multi-Distance Audio Enhancement, Low-Volume Alerting, and Speech-to-Text Transcription Using ZipEnhancer and Zipformer)*

---

## CHƯƠNG 1. ĐẶT VẤN ĐỀ & MỤC TIÊU DỰ ÁN

### 1.1. Bối cảnh thực tế
Trong các buổi họp trực tiếp kết hợp trực tuyến (hybrid meeting) hoặc ghi nhận bài giảng tại phòng học/phòng họp sử dụng một micro đặt cố định trên bàn, một vấn đề âm học phổ biến nhưng ảnh hưởng trực tiếp tới chất lượng ghi biên bản là **sự chênh lệch khoảng cách giữa người nói và micro**:
- Người ngồi gần micro (`~0,5m`) có âm lượng chuẩn (`-18,5 dBFS`), tỷ lệ tín hiệu trên nhiễu (`SNR`) cao, nhận dạng tiếng nói đạt độ chính xác rất cao.
- Người ngồi giữa bàn (`~2,0m`) hoặc xa micro / nói nhỏ (`~4,0m`) chịu đồng thời **suy hao năng lượng theo luật bình phương nghịch đảo**, **dội âm phòng họp (reverberation)**, **suy hao dải tần số cao** (làm mờ phụ âm), và **nhiễu nền cố định** (điều hòa HVAC, ù nguồn điện 50Hz, tiếng gõ phím).
- Ngoài ra, nhiều tổ chức/nhóm họp yêu cầu **bảo mật nội dung cuộc họp** và **không phụ thuộc vào API đám mây trả phí**, đòi hỏi toàn bộ luồng xử lý âm thanh và nhận dạng tiếng nói phải vận hành **100% ngoại tuyến (offline) trên CPU**.

### 1.2. Mục tiêu của dự án
1. **Xây dựng hệ thống web hoàn chỉnh (Next.js + FastAPI + SQLite):** Tích hợp quản lý phiên họp/bài giảng, xác thực người dùng (session cookie + CSRF), thu âm trình duyệt/tải tệp, bản chép lời, và kiểm duyệt nội dung.
2. **Phát triển module Cảnh báo Nói bé / Ở xa Micro theo thời gian thực (`250ms`):** Phát hiện ngay khi người nói bị nhỏ tiếng hoặc xa micro trong lúc họp, đồng thời đảm bảo **không báo sai trên khoảng lặng (Silence False Alarm Rate = 0%)**.
3. **Xây dựng pipeline Tăng cường Âm thanh Phòng họp Ngoại tuyến:** Kết hợp mô hình mạng nơ-ron **ZipEnhancer Transformer (ONNX)** để khử nhiễu/dội âm và bộ cân bằng âm lượng thích nghi có cổng tiếng nói (**Speech-Gated Adaptive AGC**) để đưa giọng xa ngang tầm giọng gần.
4. **Tích hợp Nhận dạng Tiếng nói Tiếng Việt Ngoại tuyến (`Zipformer` ONNX):** Đánh giá cả phiên bản **Offline (`Zipformer-VI-30M-int8`)** và **Streaming (`Streaming Zipformer Multilingual`)** trên CPU.
5. **Thực nghiệm định lượng nghiêm ngặt:** Đánh giá đối chứng 4 cấu hình trên 3 cự ly vật lý (`0,5m / 2,0m / 4,0m`) với bộ dữ liệu chuẩn có nhãn người viết (**Google FLEURS-vi**, `N = 30` câu, `360` lượt đo ablation + `5` phiên họp đa người nói).

---

## CHƯƠNG 2. KIẾN TRÚC HỆ THỐNG

### 2.1. Tổng quan Kiến trúc Ứng dụng
Hệ thống tuân thủ kiến trúc phân lớp rõ ràng:
- **Tầng Giao diện (Frontend — Next.js 16 / React 19 / TypeScript / Tailwind CSS):**
  - Giao diện làm việc hợp nhất gồm các phân hệ: *Tổng quan*, *Bài giảng*, **Phòng họp & Âm thanh (`MeetingAudioStudio`)**, *Kiểm duyệt*, *Bài đã xuất bản*, và *Bản ghi trên thiết bị*.
  - Tích hợp Web Audio API thu micro trực tiếp, đổi tần số mẫu về `16 kHz` ngay trên trình duyệt, gửi gói `250ms` tới máy chủ để cập nhật thanh mức âm lượng (`dBFS`), `SNR` và cảnh báo màu (`Xanh / Vàng / Đỏ`) theo thời gian thực.
- **Tầng Dịch vụ & API (Backend — FastAPI / Pydantic / SQLite):**
  - Routes tại `backend/app/main.py` chỉ thực hiện kiểm tra định dạng vận chuyển, xác thực cookie phiên và CSRF (`current_user` / `write_user`).
  - Toàn bộ nghiệp vụ xử lý âm thanh, nạp mô hình ONNX an toàn luồng (lazy-loading + lock), giám sát phiên và xử lý bất đồng bộ (`run_in_threadpool`) nằm tại `backend/app/meeting_audio/service.py`.
- **Tầng Lõi Xử lý Tín hiệu & AI Ngoại tuyến (`backend/app/meeting_audio/`):**
  - `simulator.py`: Mô phỏng phòng họp 3D Image-Source Method (ISM) kích thước `6,0 × 5,0 × 3,0m`.
  - `detector.py`: Bộ giám sát mức âm lượng Parseval-exact theo cửa sổ `250ms` và phân tích timeline 2 lượt.
  - `enhancement.py`: `SpeechGatedAdaptiveAgc`, `ZipEnhancerOnnxEnhancer` và pipeline đối chứng 4 chế độ.
  - `zipformer_asr.py`: Wrapper ngoại tuyến cho `sherpa-onnx` (`Zipformer-VI-30M-int8` và `Streaming Zipformer`).
  - `metrics.py`: Bộ đo chuẩn quốc tế `PESQ`, `STOI`, `ESTOI`, `SI-SDR`, `LSD`, `WER`, `CER`, `Precision/Recall/F1` cảnh báo.

### 2.2. Các Endpoint API Mới của Module Phòng họp & Âm thanh
| Phương thức | Đường dẫn | Quyền | Chức năng |
|---|---|---|---|
| `GET` | `/api/meeting-audio/status` | `current_user` | Trạng thái sẵn sàng của checkpoint ONNX & danh sách mẫu demo |
| `GET` | `/api/meeting-audio/benchmark` | `current_user` | Trả về bảng số liệu thực nghiệm FLEURS-vi (`N=30`) |
| `POST` | `/api/meeting-audio/monitor` | `write_user` | Nhận gói PCM `16 kHz` (`250ms`), trả về `dBFS`, `SNR`, mức cảnh báo |
| `POST` | `/api/meeting-audio/monitor/{id}/reset` | `write_user` | Xóa trạng thái phiên giám sát khi dừng thu |
| `POST` | `/api/meeting-audio/process` | `write_user` | Chẩn đoán timeline, tăng cường âm thanh & chạy Zipformer Trước–Sau |
| `POST` | `/api/meeting-audio/demo-sample` | `write_user` | Chạy trực tiếp 1 chạm trên các mẫu phòng họp chuẩn hóa |

---

## CHƯƠNG 3. THIẾT KẾ THUẬT TOÁN & MÔ HÌNH AI

### 3.1. Mô phỏng Phòng họp Vật lý Đa Cự ly (3D ISM)
Để đánh giá công bằng và lặp lại được trên cùng nội dung lời nói, hệ thống xây dựng bộ mô phỏng phòng họp `6,0 × 5,0 × 3,0m` với micro đặt tại `(3,0; 1,0; 0,85)m` và 3 vị trí người nói:
- **`near_0.5m` (Gần micro):** Âm lượng đích `-18,5 dBFS`, phản xạ sớm thấp, `SNR` cao.
- **`mid_2.0m` (Giữa bàn họp):** Âm lượng suy hao xuống `-29,9 dBFS`, dội âm trung bình, suy hao dải tần số cao (lọc zero-phase `filtfilt` tránh lệch pha).
- **`far_4.0m` (Xa micro / Nói bé):** Âm lượng suy hao xuống `-38,9 dBFS`, dội âm phòng mạnh, `SNR` âm/rất thấp kèm nhiễu điều hòa HVAC, ù nguồn 50Hz và tiếng gõ phím.

### 3.2. Bộ Phát hiện & Cảnh báo Nói bé Thời gian thực (`250ms`)
- Chia mỗi cửa sổ `250ms` thành các khung con `50ms`, áp cửa sổ Hann và tính phổ công suất chuẩn hóa theo **định lý Parseval** trong băng tần formant tiếng nói **`300–2800 Hz`**.
- Kết hợp kiểm tra độ phẳng phổ (spectral flatness) và tính liên tục trên tối thiểu 60% khung con để phân biệt chắc chắn **tiếng nói thật** với **khoảng lặng / nhiễu nền**.
- Cập nhật thích nghi mức tham chiếu người nói gần (`near_speaker_ref_dbfs`) và phân loại 3 mức:
  - **`ok`:** Tiếng nói rõ nét hoặc khoảng lặng (không cảnh báo sai).
  - **`warning`:** Âm lượng `< -26,5 dBFS`, hoặc tụt `≥ 8,5 dB`, hoặc `SNR < 11,5 dB`.
  - **`critical`:** Âm lượng `< -34,0 dBFS`, hoặc tụt `≥ 15,5 dB`, hoặc `SNR < 6,5 dB`.

### 3.3. Pipeline Tăng cường Âm thanh (`ZipEnhancer ONNX + Speech-Gated Adaptive AGC`)
1. **ZipEnhancer Transformer (ONNX, `9,59 MB`, xác thực SHA-256):**
   - Thực hiện STFT (`n_fft = 400`, `hop = 100`, nén biên độ mũ `0,3`), xử lý theo từng đoạn `2,5 giây` với vùng chồng lấp `0,5 giây` dùng cửa sổ raised-cosine overlap-add để hỗ trợ bản thu dài bất kỳ trên CPU mà không lỗi bộ nhớ.
2. **Speech-Gated Adaptive AGC theo lượt nói:**
   - Áp dụng hệ số khuếch đại đồng nhất trên từng lượt nói (nối liền các khoảng nghỉ `≤ 1,0 giây`) nhằm đưa mức tiếng nói tích cực về đích **`-18,5 dBFS`**, giữ `0 dB` (không khuếch đại) trên khoảng lặng và giới hạn đỉnh mềm (soft-knee limiter).
   - **Near-Field Clean Protection:** Bảo toàn `80%` tín hiệu gốc khi đầu vào đã gần micro và sạch (`SNR ≥ 17 dB`, `≥ -23 dBFS`).

### 3.4. Nhận dạng Tiếng nói Tiếng Việt Ngoại tuyến (`Zipformer` ONNX)
- **Offline ASR:** `sherpa-onnx-zipformer-vi-30M-int8` (lượng tử hóa INT8, chạy nhanh hơn thời gian thực trên CPU, chuyên biệt cho tiếng Việt).
- **Streaming ASR:** `sherpa-onnx-streaming-zipformer-ar_en_id_ja_ru_th_vi_zh` (giải mã trực tuyến theo gói `200ms`).

---

## CHƯƠNG 4. KẾT QUẢ THỰC NGHIỆM & PHÂN TÍCH

### 4.1. Thiết lập Bộ Dữ liệu Chuẩn (Google FLEURS-vi)
- **Bộ mẫu:** `30` câu tiếng Việt phòng thu sạch có **nhãn chuẩn do con người biên soạn** từ `google/fleurs (vi_vn/dev)`, tổng thời lượng **`250,14 giây`**.
- **Quy mô đo đạc:** `30 câu × 3 cự ly × 4 cấu hình = 360 clips` (Offline Zipformer + PESQ + STOI + ESTOI + SI-SDR + LSD + Active dBFS), tập con `N = 10` cho Streaming Zipformer, và **`5` phiên họp đa người nói gần–xa** (20 lượt nói, tổng `168,1 giây`).
- **Ngưỡng trần phòng thu sạch (Clean Studio Baseline):**
  - Offline `Zipformer-30M-VI` (`N = 30`): **WER = 3,97%** (`CER = 1,75%`).
  - Streaming `Zipformer Multilingual` (`N = 10`): **WER = 14,12%**.

### 4.2. Bảng Đối chứng Ablation theo Khoảng cách (Mean ± SD, `N = 30`)

| Cự ly | Cấu hình | Âm lượng (dBFS) | PESQ ↑ | STOI ↑ | SI-SDR (dB) ↑ | Offline Zipformer WER ↓ | Streaming WER (`N=10`) ↓ |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Gần Micro (0,5m)** | 1. Raw (Gốc) | -18,5 | **2,682 ± 0,45** | **0,845 ± 0,07** | **11,85** | **4,45%** | 10,17% |
| | 2. Speech-Gated AGC | -18,6 | 2,678 ± 0,45 | 0,844 ± 0,07 | 11,82 | **4,45%** | 10,17% |
| | 3. ZipEnhancer ONNX | -18,4 | 1,695 ± 0,36 | 0,741 ± 0,10 | 10,69 | 4,61% | **9,60%** |
| | 4. ZipEnhancer + AGC | -18,5 | 1,862 ± 0,48 | 0,755 ± 0,10 | 11,28 | 5,25% | 10,17% |
| **Giữa Bàn (2,0m)** | 1. Raw (Gốc) | -29,9 | 1,304 ± 0,12 | 0,594 ± 0,11 | 2,66 | **11,76%** | 25,99% |
| | 2. Speech-Gated AGC | -19,4 | 1,312 ± 0,12 | 0,587 ± 0,11 | 2,63 | 14,31% | 23,16% |
| | 3. ZipEnhancer ONNX | -29,7 | **1,407 ± 0,14** | **0,618 ± 0,10** | **3,06** | 16,38% | **21,47%** |
| | 4. ZipEnhancer + AGC | **-18,6** | 1,324 ± 0,11 | 0,614 ± 0,10 | 2,91 | 17,65% | 27,68% |
| **Xa Micro (4,0m)** | 1. Raw (Gốc) | -38,9 | 1,104 ± 0,06 | 0,351 ± 0,08 | -2,69 | **57,23%** | 96,05% |
| | 2. Speech-Gated AGC | -25,9 | 1,112 ± 0,06 | 0,338 ± 0,07 | -3,46 | 76,31% | 94,92% |
| | 3. ZipEnhancer ONNX | -40,7 | **1,207 ± 0,10** | **0,481 ± 0,08** | **-0,25** | 92,05% | 94,35% |
| | 4. ZipEnhancer + AGC | **-19,5** | 1,128 ± 0,05 | 0,466 ± 0,08 | -0,72 | 90,46% | **92,09%** |

### 4.3. Kết quả trên 5 Phiên họp Đa Người nói Gần–Xa (`168,1 giây`)
- **SNR trung bình phòng họp:** Tăng từ **`13,33 dB → 47,60 dB`** (`+34,27 dB` khử nhiễu nền).
- **Hiệu năng Bộ cảnh báo Nói bé / Ở xa Micro:**
  - **Window Recall:** `96,67%` | **Window Precision:** `65,10%` | **Window F1:** `72,98%`
  - **Turn Recall:** `83,33%`
  - **Tỷ lệ báo sai trên khoảng lặng (Silence False Alarm Rate):** **`0,00%`**

### 4.4. Phân tích Khoa học & Rút ra Bài học Thiết kế
1. **Chứng minh định lượng tác động của khoảng cách micro:** Khi người nói lùi từ `0,5m → 4,0m`, mức âm lượng tụt `20,4 dB`, `STOI` giảm từ `0,845 → 0,351`, khiến Offline Zipformer WER tăng **12,9 lần** (`4,45% → 57,23%`) và Streaming Zipformer sụp đổ tới `96,05%`.
2. **Giá trị rõ rệt của ZipEnhancer + AGC cho cảm nhận nghe & Streaming:** Ở `2,0m`, `ZipEnhancer` cải thiện đồng loạt `PESQ (+0,103)`, `STOI (+0,024)`, `SI-SDR (+0,40 dB)` và giảm Streaming WER từ `25,99% → 21,47%`. Ở `4,0m`, `STOI` tăng **+37% tương đối** (`0,351 → 0,481`), `SI-SDR` tăng `+2,44 dB`, và `Adaptive AGC` nâng âm lượng từ `-38,9 → -19,5 dBFS`.
3. **Phát hiện hiện tượng SE–ASR Mismatch (đóng góp phân tích quan trọng):** Khử nhiễu đơn kênh giúp tai người nghe rõ hơn nhưng tạo *over-suppression artifacts* trên các phụ âm yếu ở `4,0m`, khiến Offline `Zipformer-30M-VI` (chưa được huấn luyện lại trên audio sau khử nhiễu) tăng WER. Điều này dẫn tới 2 kết luận thực tiễn:
   - **Cảnh báo nói bé thời gian thực là bắt buộc** để khắc phục ngay tại nguồn thu.
   - **Kiến trúc tối ưu:** Tách nhánh dùng `ZipEnhancer + AGC` cho luồng nghe/lưu trữ cuộc họp, và dùng *SNR-gated bypass* hoặc kỹ thuật *Observation Adding* / fine-tune Zipformer cho nhánh Offline ASR.

---

## CHƯƠNG 5. KIỂM THỬ & TRIỂN KHAI

### 5.1. Kiểm thử Tự động (Xác minh trên Windows checkout `codex/ui-cleanup`)
- **Backend Core Audio & ONNX (`test_meeting_audio.py`):** `5 passed`.
- **Backend FastAPI Endpoints & Auth (`test_meeting_audio_api.py`):** `3 passed` (kiểm tra chặn `401` khi chưa đăng nhập, CSRF, gói `250ms` monitor, xử lý WAV và từ chối tệp lỗi `400`).
- **Frontend TypeScript, Vitest & Next.js Build:** `tsc --noEmit` (`0` lỗi), Vitest (`11` test files, `50/50` tests passed), `next build` thành công.

### 5.2. Định hướng Triển khai & Phát triển Tiếp theo
- **Triển khai cục bộ (Demo Offline):** Xem [DEMO_RUNBOOK.md](DEMO_RUNBOOK.md).
- **Triển khai cập nhật Azure VM:** Xem [AZURE_UPDATE_CHECKLIST.md](AZURE_UPDATE_CHECKLIST.md) (lưu ý cấu hình RAM 4 GB trên `Standard B2als_v2` và giữ nguyên HTTPS/Caddy/systemd/Auth).
- **Hướng phát triển tương lai:** Thu thập thêm dữ liệu phòng họp tiếng Việt thực tế đa giới tính, áp dụng *Observation Adding* / fine-tune Zipformer trên dữ liệu sau ZipEnhancer, và hỗ trợ mảng nhiều micro (multi-channel beamforming) cho phòng họp lớn.
