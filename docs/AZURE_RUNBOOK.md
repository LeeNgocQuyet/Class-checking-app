# Vận hành Azure VM

Cập nhật: 19/10/2026. Cấu hình bên dưới do người dùng cung cấp; chưa kiểm tra
trực tiếp SSH trong phiên này. Hiện trạng và giới hạn: [CURRENT_STATE.md](CURRENT_STATE.md).

## Mô hình hiện tại

Một VM Ubuntu chạy systemd, không dùng Docker/PM2:

```text
Trình duyệt -- HTTP :80 --> Caddy
                            |-- /api/* --> FastAPI 127.0.0.1:8000
                            |-- còn lại -> Next.js 127.0.0.1:3000

Worker --> AI providers / API portal
API + Worker --> SQLite và media trên filesystem VM
```

Repo: `/home/azureuser/Class-checking-app`.
Không mặc định cấu hình localhost Windows phản ánh môi trường VM.

## Thu thập hiện trạng (chỉ đọc)

Chạy trong terminal SSH trên VM, không phải terminal Windows:

```bash
cd /home/azureuser/Class-checking-app
pwd
git branch --show-current
git log -1 --format='%h %ad %s' --date=iso-strict
git status --short
cat /etc/os-release

systemctl is-active lectureflow-api lectureflow-worker lectureflow-frontend caddy
systemctl is-enabled lectureflow-api lectureflow-worker lectureflow-frontend caddy
systemctl show lectureflow-api lectureflow-worker lectureflow-frontend caddy \
  -p Id -p User -p WorkingDirectory -p FragmentPath -p EnvironmentFiles

curl --fail --silent --show-error http://127.0.0.1:8000/api/health
curl --fail --silent --show-error http://127.0.0.1/api/health
```

Các lệnh trên không yêu cầu xuất nội dung env. Một unit inactive/disabled có thể
trả mã khác 0; giữ kết quả để phân tích. Commit checkout chưa đủ chứng minh
revision frontend build đang phục vụ; cần đối chiếu lần build/restart.

Kiểm tra file Caddy/unit tại VM khi cần để xác nhận routing và đường dẫn chạy.
Không đưa nguyên file hoặc log lên Git/chat trước khi bỏ secret nếu có.

## Cấu hình AI

Chỉ khi xác nhận API/worker dùng `backend/.env`, tạo hoặc sửa tại VM:

```bash
cd /home/azureuser/Class-checking-app/backend
[ -f .env ] || cp .env.example .env
chmod 600 .env
nano .env
```

Điền `GROQ_API_KEY` và `GEMINI_API_KEY` trực tiếp trong editor. Không ghi key vào
lệnh shell, `.env.example`, frontend, Git hoặc tài liệu. User chạy dịch vụ phải
có quyền đọc file; cần kiểm tra User của unit trước khi đổi owner/quyền.
API và worker cần cùng cấu hình provider và DATA_DIR. Đặt PORTAL_URL theo endpoint
API nội bộ thực tế; không tự thay cấu hình đang chạy bằng mẫu.

Sau khi lưu cấu hình đã xác nhận:

```bash
sudo systemctl restart lectureflow-api lectureflow-worker
systemctl is-active lectureflow-api lectureflow-worker
curl --fail --silent --show-error http://127.0.0.1:8000/api/health
```

`groq_configured`/`gemini_configured` chỉ báo có key; không xác nhận key hợp lệ,
quota hoặc chất lượng. Nghiệm thu bằng audio ngắn được phép gửi tới nhà cung cấp.
Restart có thể ngắt job đang chạy; kiểm tra hàng đợi và phục hồi sau restart.

## Log và trạng thái

```bash
sudo journalctl -u lectureflow-api -n 100 --no-pager
sudo journalctl -u lectureflow-worker -n 100 --no-pager
sudo journalctl -u lectureflow-frontend -n 100 --no-pager
sudo journalctl -u caddy -n 100 --no-pager
```

Đọc tại VM; chỉ chia sẻ phần lỗi cần thiết sau khi bỏ thông tin nhạy cảm.

## Cập nhật mã nguồn

Quy trình hiện được báo cáo là thủ công: pull, cài/build khi cần, restart systemd.
Chưa có CI/CD hoặc lệnh cập nhật chuẩn được nghiệm thu. Trước cập nhật cần xác
nhận branch/revision, giữ thay đổi cục bộ, backup dữ liệu và ghi nhận revision để
rollback. Không reset/clean hoặc ghi đè `.env`/media/database.

Đặc biệt, main đã có auth nhưng VM chưa xác nhận revision. Khi nâng lên bản auth,
đọc `docs/AUTH.md` của bản đó, tạo tài khoản bằng CLI và kiểm tra quyền sở hữu dữ
liệu cũ. Không tắt auth để tránh lỗi đăng nhập.

## Công việc vận hành còn lại

- Xác minh cấu hình unit/Caddy và DATA_DIR, sau đó ghi lệnh build/update chính xác.
- Cấu hình domain/HTTPS theo hệ thống Caddy hiện có; đối chiếu cấu hình cookie
  auth và frontend origins nếu revision đang chạy có auth.
- Nghiệm thu Chrome capture trên đường truy cập thực tế.
- Backup SQLite nhất quán (có tính đến WAL), media và quy trình restore; không
  coi copy riêng file SQLite khi đang ghi là backup đã kiểm chứng.
- Quyết định Docker/Compose sau khi hiểu vận hành hiện tại; không cần chuyển
  khỏi systemd chỉ để cấu hình domain/HTTPS.
