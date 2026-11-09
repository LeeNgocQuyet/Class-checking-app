# Hiện trạng LectureFlow

Cập nhật: 27/10/2026. Đọc tài liệu này trước khi lập kế hoạch hoặc tiếp tục phiên.
Đây là hiện trạng có ghi nguồn xác nhận, không phải chứng nhận nghiệm thu Azure.
Hướng dẫn vận hành: [AZURE_RUNBOOK.md](AZURE_RUNBOOK.md).

## Sau cập nhật VM ngày 27/10/2026

### Điểm dừng để trao đổi giảng viên

Người dùng yêu cầu lưu tiến độ, chưa tiếp tục tạo Blob Storage. Ghi chú chi tiết
về vận hành, giá đề xuất, luồng đăng nhập, vòng đời dữ liệu và các câu hỏi cần
chốt: [OPERATIONS_AND_DATA_REVIEW.md](OPERATIONS_AND_DATA_REVIEW.md).

- Health HTTPS đã trả `ok=true`, `worker_online=true`; có key cấu hình không
  chứng minh đã gọi AI thật. Cả bốn dịch vụ active/enabled; Caddy đã có
  Restart=on-failure/5s, ba dịch vụ ứng dụng Restart=always/5s.
- Journald active; đã hướng dẫn persistent/300M/14 ngày, chưa kiểm tra cấu hình
  hợp nhất. Đã yêu cầu chạy lại flush vì dòng dán lệnh có thể bị dính.
- Backup thủ công mới được giải nén riêng và SQLite integrity_check trả ok.
  Chưa diễn tập phục hồi toàn ứng dụng, chưa có timer backup hoặc bản ngoài VM.
- Đề xuất Blob Storage GPv2 Hot LRS Central India, private, Managed Identity,
  backup 03:00 giờ Việt Nam/giữ 14 bản: chưa được duyệt tạo tài nguyên. Không
  nhầm đề xuất này với việc di chuyển media live sang Blob.
- Người dùng đã sửa env theo hướng dẫn HTTPS và restart; chưa nhận xác nhận
  riêng đăng nhập trên hostname HTTPS/cookie Secure. Đăng nhập admin trước đó
  đã được xác nhận. Các ghi nhận "chưa" bên dưới được đọc theo từng mốc lịch sử.

### HTTPS (đối chiếu sau cập nhật)

- Người dùng cấu hình DNS `lectureflow.centralindia.cloudapp.azure.com`; đầu ra
  `getent ahostsv4` trỏ tới `20.219.26.111`. Public IP là bằng chứng tại thời điểm
  đối chiếu, không phải giá trị cố định để dùng trong các lần triển khai sau.
- Caddy `2.6.2` dùng hostname trên, giữ nguyên prefix `/api/*` khi proxy tới
  `127.0.0.1:8000`; các đường dẫn còn lại proxy tới `127.0.0.1:3000`.
- Validate hợp lệ, reload thành công; socket TCP 80/443 đang lắng nghe, UFW
  `inactive`. Log xác nhận cấp chứng chỉ thành công qua HTTP-01 sau khi TLS-ALPN-01
  timeout. Curl HTTPS với resolve về loopback trả HTTP/2 200, không bỏ qua TLS.
- Sau bước kiểm tra/mở cổng Azure, người dùng xác nhận truy cập HTTPS từ ngoài
  thành công. Chưa có ảnh hoặc bản xuất NSG để đối chiếu rule thực tế.
- Chưa xác nhận `SESSION_COOKIE_SECURE=true`, origin HTTPS trong cấu hình API
  hoặc đăng nhập trên hostname HTTPS. Chưa nghiệm thu tự gia hạn chứng chỉ.
- Log retention, monitoring, backup định kỳ/ngoài VM, restore và rollback vẫn
  chưa thiết lập/nghiệm thu trong hội thoại.

Nguồn: kết quả terminal và xác nhận do người dùng gửi trong hội thoại; agent
không có phiên SSH trực tiếp. Các mục ngày 19/10 và phần trước cập nhật bên dưới
là lịch sử, không thay thế các bằng chứng mới này.

- GitHub API xác nhận PR #10 đã merge vào main tại `8c7fa8c`.
- Đầu ra SSH xác nhận checkout VM ở `main`, HEAD `8c7fa8c`; cài requirements
  backend và `npm ci` hoàn tất; `npm run build`/TypeScript thành công trên VM,
  có các route `/`, `/login`, `/portal`.
- ExecStart API: `backend/.venv/bin/python -m uvicorn app.main:app --host
  127.0.0.1 --port 8000`; worker: cùng Python, `-m app.worker`; frontend:
  `/usr/bin/npm run start`. Đây là đường dẫn tương đối theo repo đã xác nhận.
- Người dùng đã dừng ba dịch vụ ứng dụng rồi tạo archive bằng tar từ
  `backend/data` và `backend/.env`, lưu dưới `~/lectureflow-backups/<timestamp>/`.
  Danh sách archive đọc được gồm `data/lectureflow.sqlite` và `.env`; chưa kiểm
  chứng restore, integrity SQLite hoặc có bản sao ngoài VM. Không coi đây là
  backup tự động. Dữ liệu trước cập nhật 56 KiB, ổ đĩa còn khoảng 57 GiB tại lần đo.
- Người dùng xác nhận tạo admin, mở website và đăng nhập admin thành công.
  Chưa nhận đầu ra health hoặc trạng thái cả bốn dịch vụ sau khi khởi động lại;
  việc đăng nhập không thay thế xác nhận worker hoạt động.
- `npm ci` báo 7 lỗ hổng (2 moderate, 4 high, 1 critical). Chưa có chi tiết
  `npm audit`; chưa phân loại ảnh hưởng hoặc thay dependency trong đợt cập nhật.
- Đã thiết lập deploy key SSH cho repo và pull thành công theo người dùng;
  remote `origin` trên VM chưa được xác nhận đổi từ HTTPS sang SSH.
- Chưa xác nhận domain/HTTPS, log retention, monitoring/alerts, lịch backup,
  restore hoặc rollback. Tình trạng thu hồi/thay key AI từng lộ chưa xác nhận;
  không lưu giá trị key trong tài liệu.
- Người dùng tạm hoãn nghiệm thu AI/upload/capture; ưu tiên tiếp theo là vận hành
  một VM: domain/HTTPS, cấu hình, log, giám sát, backup/restore và update/rollback.

## Đối chiếu VM trước cập nhật ngày 27/10/2026

Nguồn: đầu ra terminal SSH do người dùng gửi ngày 27/10/2026, không phải phiên SSH
trực tiếp của agent.

- Checkout VM ở nhánh `main`, HEAD `49ce107` (22/09/2026, merge PR #8), trước
  commit auth `0db9b26` và các thay đổi UI ngày 19/10. Chưa đối chiếu revision
  thực tế của tiến trình API/worker hoặc build frontend đang phục vụ.
- `git status --short` chỉ liệt kê ba file untracked: `backend/--host`,
  `backend/--port`, `backend/--root-path`. Chưa xác định nội dung; giữ nguyên.
- `lectureflow-api`, `lectureflow-worker`, `lectureflow-frontend`, `caddy` đều
  `active`; kết quả này không thay thế kiểm tra health hoặc nghiệm thu chức năng.
- API/worker chạy với user `azureuser`, WorkingDirectory
  `/home/azureuser/Class-checking-app/backend`; frontend cùng user, thư mục
  `/home/azureuser/Class-checking-app/frontend`.
- Thuộc tính `EnvironmentFiles` không xuất hiện trong đầu ra được gửi. Chưa
  xác nhận cách nạp env, ExecStart/virtualenv, DATA_DIR, cấu hình Caddy hoặc key.
- Chưa pull, build, restart hoặc cập nhật ứng dụng trên VM trong bước đối chiếu này.

Các thông tin ngày 19/10 bên dưới giữ làm lịch sử; dùng đối chiếu trên cho HEAD
checkout VM, không suy ra rằng tiến trình/build đang chạy cùng HEAD đó.

## Nguồn thông tin (ghi nhận ngày 19/10/2026)

- **Người dùng cung cấp ngày 19/10/2026:** cấu hình và kết quả deployment Azure
  bên dưới. Chưa có đầu ra SSH được đối chiếu trong phiên này.
- **Git đã kiểm tra ngày 19/10/2026:** fetch origin và đọc nhánh trực tiếp từ
  GitHub; `origin/main` tại `0db9b26`, đã merge PR #9 về auth/authorization.
- **Kiểm thử local:** xem [VALIDATION.md](VALIDATION.md). Không dùng kết quả
  local để kết luận môi trường Azure hoạt động hoặc đã chạy cùng phiên bản.

## Azure đang có

| Hạng mục | Người dùng báo cáo |
|---|---|
| VM | Một Azure VM `lectureflow-vm`, Ubuntu Server 24.04 LTS |
| Tài nguyên | `Standard B2als_v2`, 2 vCPU / 4 GB RAM |
| Dự án | `/home/azureuser/Class-checking-app`, repo `LeeNgocQuyet/Class-checking-app` |
| Dịch vụ | Frontend Next.js, FastAPI API và worker trên cùng VM |
| Quản lý tiến trình | systemd: `lectureflow-api.service`, `lectureflow-worker.service`, `lectureflow-frontend.service`, `caddy.service` |
| Truy cập | HTTP qua public IP; chưa cấu hình domain/HTTPS |
| Reverse proxy | Caddy port 80; `/api/*` tới API, các đường dẫn còn lại tới Next.js |
| Cổng nội bộ | Frontend `127.0.0.1:3000`, API `127.0.0.1:8000` |
| Cấu hình backend | Dự kiến `backend/.env`; cần đối chiếu cấu hình systemd/đường dẫn thực tế |
| Dữ liệu | Báo cáo SQLite `backend/data/lectureflow.sqlite`, media `backend/data/media`; cần xác nhận DATA_DIR thực tế chung cho API/worker |
| Cập nhật | Thủ công: Git pull, cài/build khi cần, restart dịch vụ; chưa CI/CD |
| Reboot | Người dùng đã kiểm tra API, worker, frontend và Caddy tự lên lại |
| Backup | Chưa cấu hình backup tự động SQLite/media; chưa ghi nhận nghiệm thu restore |

Public IP không được cố định trong hướng dẫn Git; dùng `<VM_PUBLIC_IP>` và đối
chiếu Azure khi cần. Không ghi key, mật khẩu, private key hoặc nội dung `.env`.

## Mức nghiệm thu trên VM

- Frontend public truy cập được; Caddy/API routing hoạt động.
- `/api/health` đã trả `ok: true`, `worker_online: true` theo người dùng.
- Lúc deployment chưa có Groq/Gemini key. Trạng thái key sau các bước SSH gần đây
  chưa được xác nhận; không mặc định vẫn thiếu hoặc đã cấu hình thành công.
- Chưa xác nhận end-to-end upload thật, STT thật, tạo MCQ thật và xuất bản trên VM.
- Chưa xác nhận Chrome capture trên deployment. HTTP public hiện tại cần được
  xử lý trong bước nghiệm thu truy cập/capture; không coi localhost Windows là
  bằng chứng cho Chrome truy cập VM.

## Git và khác biệt phiên bản

- GitHub `main`: `0db9b26`, merge PR #9; có login, vai trò user/admin, session,
  CSRF và quyền sở hữu tài nguyên. Xem `docs/AUTH.md` trên phiên bản main đó.
- Người dùng mô tả deployment chưa có login. Điều này **chưa được đối chiếu**
  với commit đang chạy trên VM; không kết luận toàn dự án chưa có auth.
- Checkout Windows hiện tại: `codex/ui-cleanup`. Đã tích hợp main có auth bằng
  merge `d127be7`; không còn dựa trên nền trước auth. Các sửa UI/tài liệu được
  lưu thành các commit theo Conventional Commits, xem Git log và
  [UI_REVIEW.md](UI_REVIEW.md). Chưa triển khai các sửa này lên Azure.
- Remote đã có `codex/stage1-validation` tại `f51cada`. Nhánh UI chưa push tại
  lần kiểm tra. Luôn đọc lại Git thay vì dùng trạng thái này vĩnh viễn.
- Không tìm thấy Dockerfile/Compose, systemd unit, Caddyfile hoặc tài liệu Azure
  trong các nhánh/lịch sử Git đã kiểm tra. Điều đó không phủ nhận deployment
  thủ công trên VM; nội dung cấu hình VM vẫn cần thu thập riêng.

## Kế hoạch đã điều chỉnh

1. **Nền tảng local:** sau tích hợp auth và sửa UI, 76 backend test, 50 frontend
   test, TypeScript và build đạt. Các kết quả 70/38 trước đó là lịch sử trước auth.
2. **Hiện đang làm:** xác minh branch/commit VM, systemd và đường dẫn cấu hình/
   dữ liệu; cấu hình AI an toàn; nghiệm thu audio thật qua upload, transcript,
   MCQ, review/approve/publish. Kiểm tra đăng nhập theo đúng revision triển khai.
3. **Chất lượng AI (M1):** đánh giá 3–5 bài giảng được phép sử dụng; nguồn hỗ trợ
   đáp án, mức phải sửa, thời gian và quota; chốt model/cấu hình theo kết quả.
4. **Độ tin cậy:** sửa lỗi từ nghiệm thu, mất mạng/reload/restart, audio và recovery.
5. **Vận hành Azure:** tiếp tục từ systemd/Caddy đang có. Domain/HTTPS và backup/
   restore còn cần thực hiện/xác minh. Docker/Compose chỉ là phương án đóng gói
   tùy chọn, không phải điều kiện để ghi nhận deployment hoặc làm HTTPS.

Chưa tự chuyển hệ thống sang Docker, thuê dịch vụ hoặc triển khai production.
Mock portal vẫn là mô phỏng; chưa có tích hợp trường thật.

## Thông tin còn thiếu

- Nhánh, commit, thay đổi cục bộ và revision build frontend đang phục vụ trên VM.
- User, WorkingDirectory, đường dẫn virtualenv/build và env file của từng unit;
  đường dẫn dữ liệu thực tế API/worker. Cùng VM chưa đủ chứng minh cùng DATA_DIR.
- Caddyfile thực tế, cách giữ nguyên prefix `/api`, cấu hình truy cập mạng Azure.
- Key đã được cấu hình chưa (chỉ trạng thái boolean), key/quota có gọi được thật không.
- Trạng thái auth trên VM; người vận hành quản lý tài khoản thế nào nếu đã có auth.
- Quy trình backup/restore, cập nhật và rollback được nghiệm thu.

Khi nhận đầu ra VM, cập nhật nguồn xác nhận và các mục này; đánh dấu thông tin
không còn đúng là lịch sử, không ghi đè unknown bằng suy đoán.
