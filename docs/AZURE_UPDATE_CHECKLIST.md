# Checklist Cập nhật & Triển khai lên Azure VM (An toàn, Giữ nguyên Auth & HTTPS)

Cập nhật: 20/12/2026.  
**Nguyên tắc bắt buộc (theo `AGENTS.md` và `docs/CURRENT_STATE.md`):**
- Không coi kết quả chạy local Windows (`127.0.0.1:3000` / `8000`) là bằng chứng trạng thái của Azure VM.
- Không xóa hoặc ghi đè `backend/.env`, `backend/data/lectureflow.sqlite`, `backend/data/media`, cấu hình `Caddyfile`, hay tắt xác thực (`auth`).
- Ghi nhận commit hiện tại trên VM trước khi cập nhật để có thể rollback ngay nếu cần.

---

## 1. Lưu ý Tài nguyên trên Azure VM (`Standard B2als_v2` — 2 vCPU / 4 GB RAM)
- Các checkpoint ONNX mới (`ZipEnhancer ~9.6 MB`, `Zipformer-VI-30M-int8 ~45 MB`) **nhẹ về đĩa và RAM (~300–500 MB khi nạp)**, phù hợp với VM 4 GB RAM vì `MeetingAudioService` nạp lười (lazy-load) chỉ khi có request vào `/api/meeting-audio/*`.
- Tuy nhiên, trên 2 vCPU nên cài đặt `num_threads=2` (hoặc giữ mặc định nếu ít người dùng đồng thời) và **chỉ tải 2 model cần cho web app** (`zipenhancer-onnx` + `zipformer-vi-30m-int8`), không chạy benchmark `N=30` trên VM production.
- **Lưu ý bảo mật trình duyệt (HTTPS):** Thu micro trực tiếp (`navigator.mediaDevices.getUserMedia`) **yêu cầu HTTPS** (hoặc `localhost`). Truy cập qua domain HTTPS đã cấu hình trên Caddy (`https://lectureflow.centralindia.cloudapp.azure.com`) sẽ cho phép thu micro trực tiếp trên trình duyệt!

---

## 2. Bước 1 — Chuẩn bị Nhánh Git từ Máy Windows (Trước khi SSH vào VM)
Hiện tại checkout Windows đang ở nhánh `codex/ui-cleanup` (chứa toàn bộ tích hợp `MeetingAudioStudio` + `service.py` + `main.py` đã pass 50 frontend test & backend test).
1. Kiểm tra `git status` và commit sạch các file mã nguồn (KHÔNG commit `.env`, `data/`, `artifacts/`):
   ```powershell
   git status -sb
   # Chỉ stage mã nguồn backend/, frontend/, scripts/, docs/
   ```
2. Push lên GitHub (`codex/ui-cleanup` hoặc tạo PR merge vào `main` sau khi review).

---

## 3. Bước 2 — Kiểm tra Hiện trạng & Sao lưu trên Azure VM (SSH)
Chạy trực tiếp trên SSH của Azure VM (`/home/azureuser/Class-checking-app`):

```bash
cd /home/azureuser/Class-checking-app
git branch --show-current
git log -1 --format='%h %ad %s' --date=iso-strict
git status --short
systemctl is-active lectureflow-api lectureflow-worker lectureflow-frontend caddy
df -h /
free -h
```

**Sao lưu SQLite & `.env` trước khi cập nhật (ghi lại commit cũ để rollback):**
```bash
TS=$(date +%Y%m%d_%H%M%S)
mkdir -p ~/lectureflow-backups/$TS
git rev-parse HEAD > ~/lectureflow-backups/$TS/previous_commit.txt
sudo systemctl stop lectureflow-api lectureflow-worker lectureflow-frontend
tar -czf ~/lectureflow-backups/$TS/data_and_env.tar.gz -C /home/azureuser/Class-checking-app/backend data .env
```

---

## 4. Bước 3 — Kéo Mã nguồn, Cài Gói ONNX, Tải Model & Build Frontend trên VM

```bash
cd /home/azureuser/Class-checking-app
git fetch origin
# Chọn đúng nhánh đã merge/push (ví dụ main hoặc codex/ui-cleanup)
git pull --ff-only

# 1. Cài thêm thư viện cho module meeting_audio vào virtualenv của backend
backend/.venv/bin/pip install --upgrade onnxruntime sherpa-onnx soundfile scipy numpy huggingface-hub

# 2. Tải 2 checkpoint ONNX đã xác thực SHA-256 (ZipEnhancer + Zipformer-VI-30M-int8)
backend/.venv/bin/python scripts/download_meeting_models.py

# 3. Build lại Next.js frontend
cd /home/azureuser/Class-checking-app/frontend
npm ci
npm run build
```

---

## 5. Bước 4 — Khởi động lại Dịch vụ & Nghiệm thu trên HTTPS

```bash
sudo systemctl start lectureflow-api lectureflow-worker lectureflow-frontend
systemctl is-active lectureflow-api lectureflow-worker lectureflow-frontend caddy

# Kiểm tra health nội bộ
curl --fail --silent --show-error http://127.0.0.1:8000/api/health
echo ""

# Kiểm tra log nếu có lỗi
sudo journalctl -u lectureflow-api -n 50 --no-pager
sudo journalctl -u lectureflow-frontend -n 50 --no-pager
```

**Nghiệm thu trên trình duyệt qua HTTPS:**
1. Mở `https://lectureflow.centralindia.cloudapp.azure.com` → đăng nhập bằng tài khoản admin/teacher.
2. Mở tab **`Phòng họp & Âm thanh`** → kiểm tra 2 nhãn xanh **`ZipEnhancer ONNX: Sẵn sàng`** và **`Zipformer-VI-30M: Sẵn sàng`**.
3. Thử thu micro `5 giây` (nói gần rồi nói xa) → xác nhận cảnh báo `250ms` và đối chứng Trước–Sau hoạt động mượt trên HTTPS.

---

## 6. Rollback nhanh nếu gặp sự cố
```bash
cd /home/azureuser/Class-checking-app
PREV=$(cat ~/lectureflow-backups/<TIMESTAMP>/previous_commit.txt)
sudo systemctl stop lectureflow-api lectureflow-worker lectureflow-frontend
git checkout "$PREV"
cd frontend && npm run build
sudo systemctl start lectureflow-api lectureflow-worker lectureflow-frontend
```
