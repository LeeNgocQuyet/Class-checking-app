# Bàn giao sang Ubuntu — 2026-09-22

> **Tài liệu lịch sử, không phải hiện trạng deployment.** Từ thông tin người dùng
> cung cấp ngày 19/10/2026, Azure VM đã chạy frontend/API/worker và Caddy bằng
> systemd. Đọc [CURRENT_STATE.md](CURRENT_STATE.md) và
> [AZURE_RUNBOOK.md](AZURE_RUNBOOK.md) trước khi tiếp tục. Các mô tả chưa deploy,
> chưa auth hoặc chưa làm M4/M5 bên dưới thuộc thời điểm cũ; xác minh revision
> trước khi áp dụng. GitHub main đã có auth; revision trên VM còn chưa xác nhận.

## Cập nhật mới nhất: M5

Nhánh `codex/meet-recording-buffer` được tạo từ M4 chưa push. Đã bổ sung IndexedDB
để lưu các đoạn Meet, khôi phục/upload giữ metadata M4, cảnh báo partial/quota,
Web Locks giữa tab và xóa có xác nhận. Đọc `docs/RECORDING_BUFFER.md`.
M1 chọn model vẫn hoãn; M3 vẫn chưa làm. Mục Tiến độ bên dưới đã cập nhật M4/M5.
Khi chuyển Ubuntu cần mang theo cả nhánh có M4/M5, `npm ci` để cài dev dependency
fake-indexeddb nếu chạy test, và nghiệm thu Chrome thật. IndexedDB trên Windows
không tự chuyển sang Ubuntu; tải bản ghi cần giữ thành file trước khi đổi OS.

## Cập nhật sau bàn giao: M4

Người dùng yêu cầu triển khai M4 trước khi tiếp tục M3. Nhánh `codex/resumable-upload`
được tạo từ origin/main eabe130 (đã có M2), mang theo tài liệu bàn giao này.
Đã bổ sung upload theo phần, checksum, resume, hoàn tất idempotent, UI progress/pause
và công cụ dọn phần tạm offline. Đọc `docs/RESUMABLE_UPLOAD.md` và kiểm tra Git/test
hiện tại. M3 vẫn chưa triển khai; các mục "M4 chưa làm" bên dưới là lịch sử trước
lần cập nhật này. Không cần triển khai lại M4 khi chuyển Ubuntu; cần nghiệm thu
Chrome/Ubuntu theo checklist trong tài liệu mới. Chưa push nhánh trong phiên này.

## Đọc trước khi tiếp tục

Đọc `AGENTS.md`, `README.md`, `docs/AI_RELIABILITY.md` và
`docs/DURABLE_WORKER.md`. Đây là context bàn giao; luôn kiểm tra code và Git hiện
tại trước khi sửa. Người dùng chuyển sang Ubuntu dual boot để hoàn thiện dự án.

## Mục tiêu và phạm vi

LectureFlow: thu âm tab Google Meet trên Chrome hoặc upload media → STT → tạo
MCQ có source IDs → giảng viên chỉnh sửa, phê duyệt → xuất bản sang mock portal.
Ưu tiên xử lý quota API, chạy độc lập khỏi máy phát triển và phục hồi khi lỗi.
Không âm thầm dùng dữ liệu mẫu thay cho nội dung thật. API keys chỉ ở backend.
Chưa có đăng nhập, tích hợp trường thật hoặc phạm vi production.

Stack: Next.js/TypeScript/Tailwind; FastAPI/Pydantic/SQLite; FFmpeg; Groq STT và
Gemini. Routes chỉ kiểm tra transport; services giữ nghiệp vụ; adapter bên ngoài
triển khai domain interfaces. Backend phải giữ approval/revision/source rules.

## Tiến độ

- M0: người dùng thông báo đã merge vào main.
- M1: đánh giá/chọn model ngôn ngữ còn tạm hoãn. Đã có cấu hình AI, retry hữu hạn,
  pacing, checkpoint STT, ngân sách token và cache nhóm quiz. Không hiểu việc này
  là đã nghiệm thu chất lượng AI thật.
- M2: đã triển khai hàng đợi SQLite bền vững và worker riêng. Người dùng thông báo
  đã merge vào main. API trả 202 + job_id; transaction, lease, heartbeat, token
  sở hữu chống worker cũ ghi đè; lịch retry bền vững; publication idempotency.
  Xem DURABLE_WORKER.md để biết giới hạn và checkpoint nghiệm thu.
- M3: mới thống nhất kế hoạch bên dưới, CHƯA có Dockerfile/Compose hoặc deploy
  được xác minh trong checkout Windows tại thời điểm bàn giao.
- M4: đã triển khai upload theo phần có checksum, pause/resume, complete
  idempotent và công cụ dọn tạm offline. Cần nghiệm thu Chrome/Ubuntu thực tế;
  xem `docs/RESUMABLE_UPLOAD.md`.
- M5: đã triển khai bộ đệm capture Meet bằng IndexedDB, khôi phục/tải về,
  Web Locks và xóa có xác nhận. Cần nghiệm thu Chrome/Ubuntu thực tế;
  xem `docs/RECORDING_BUFFER.md`.

Nghiệm thu giai đoạn 1 ngày 19/10/2026 trên Windows: 70 backend tests,
38 frontend tests, TypeScript và production build đạt. Xem `docs/VALIDATION.md`.

Lần nghiệm thu M2 trước đây ghi nhận 59 backend tests, 17 frontend tests và
frontend build/typecheck đạt trên Windows. Đây là kết quả lịch sử, cần kiểm tra
lại trên Ubuntu; không phải kết quả test của lần bàn giao này.

## Git và cách làm việc

Checkout Windows khi bàn giao: `codex/durable-worker`, theo dõi
`origin/codex/durable-worker`, sạch trước khi thêm tài liệu này. Chưa fetch để xác
minh main mới nhất. M2 có các commit 762123e, f80bd84, 5d9e720.

Trên Ubuntu: kiểm tra `git status`, fetch origin và xác minh M2 đã nằm trong main;
chỉ fast-forward khi phù hợp. Tạo nhánh `codex/m3-ubuntu` từ main đã xác minh.
Người dùng muốn xử lý từng phần và commit theo checkpoint. Không tự push hoặc
provision dịch vụ trả phí khi chưa được yêu cầu. Không ghi đè thay đổi có sẵn.

## Kế hoạch M3 đã đề xuất

Một VPS Ubuntu + Docker Compose, gồm Caddy, frontend Next.js, backend FastAPI và
MỘT worker. SQLite và media dùng chung volume trên ổ đĩa local cùng host.
Không đưa SQLite lên network filesystem; chưa cần Redis/Celery, Kubernetes,
microservices, CloudFront hay API Gateway. AI tiếp tục qua API nên chưa cần GPU.
Cloud không làm tăng quota AI miễn phí.

| Checkpoint | Công việc | Nghiệm thu |
|---|---|---|
| CP3.1 | Dockerfile, Compose, env/network | Frontend → API → worker chạy local bằng Compose |
| CP3.2 | Volume, restart policy, health check | Recreate container giữ dữ liệu; worker nhận lại job bị ngắt |
| CP3.3 | VPS, DNS, Caddy HTTPS, giới hạn truy cập | Domain HTTPS và Chrome capture/upload hoạt động |
| CP3.4 | Backup SQLite nhất quán + media, bản sao ngoài VPS | Khôi phục thành công vào môi trường sạch |

Bắt đầu CP3.1–CP3.2 trên Ubuntu local, chưa cần thuê VPS. Ngân sách, nhà cung cấp,
domain và VPS chưa chốt. Ước lượng ban đầu 2 vCPU/4 GB RAM/40–80 GB SSD cho nhóm
thử nghiệm nhỏ, cần đo thực tế. M3 là server thử nghiệm giới hạn truy cập, chưa
phải mở công khai cho mọi người khi chưa có authentication.

Điểm cần sửa/kiểm tra khi container hóa:

- Script hiện tại là PowerShell; bổ sung hướng dẫn/lệnh Linux hoặc Compose.
- Next.js hiện bind 127.0.0.1; container cần bind 0.0.0.0 bên trong.
- BACKEND_URL dùng DNS service backend; PORTAL_URL của worker phải tới API bằng
  service DNS, không dùng loopback của container worker.
- API và worker cùng DATA_DIR và cấu hình provider; key không được bake vào image.
- Đóng gói và kiểm tra FFmpeg trên Linux, khóa dependency/runtime phù hợp.
- Proxy phải hỗ trợ giới hạn upload hiện tại; giữ cùng origin cho trình duyệt.
- Kiểm tra Chrome tab audio thực tế trên Ubuntu; không suy luận thành công từ test.
- Backup SQLite đang dùng WAL phải nhất quán; không chỉ copy file .sqlite đang chạy.
- restart policy không tự sửa container bị đánh dấu unhealthy; thiết kế kiểm tra
  và phục hồi cần phản ánh điều đó.

## Chuyển máy an toàn

Ưu tiên clone vào filesystem Linux trong home, chẳng hạn `~/projects/duan`.
Mang tài liệu này theo nếu nó chưa có trên remote. Không chép `.venv`,
`node_modules`, `.next` từ Windows; tạo/cài lại dependency cho Linux.

`backend/.env` và `backend/data` không nằm trong Git. Nếu cần giữ dữ liệu cũ:
dừng cả API và worker trên Windows, sao lưu rồi chép toàn bộ `backend/data`
(bao gồm SQLite và media) sang Ubuntu. Giữ bản Windows làm dự phòng. Kiểm tra
đường dẫn tuyệt đối Windows được lưu trong DB/config trước khi chạy; nếu có,
viết migration hoặc hướng dẫn chuyển phù hợp, không mặc định dữ liệu portable.
Chép secret riêng tư, không gửi vào hội thoại hoặc commit. Đổi DATA_DIR dạng
`C:/...` nếu có sang đường dẫn Linux. Nếu không cần dữ liệu cũ, tạo môi trường
mới từ `.env.example` và dùng demo fixture có nhãn để smoke test.

## Prompt cho phiên mới

> Tôi tiếp tục LectureFlow trên Ubuntu sau khi chuyển từ Windows dual boot.
> Hãy đọc AGENTS.md và docs/UBUNTU_HANDOFF.md cùng các tài liệu được tham chiếu.
> M2 đã được tôi merge; M1 chọn model vẫn hoãn. Kiểm tra Git và môi trường trước,
> xác minh main có M2, tạo nhánh codex/m3-ubuntu rồi triển khai CP3.1–CP3.2 của M3,
> kiểm thử và commit từng phần. Chưa thuê cloud hoặc deploy public. Giữ nguyên
> dữ liệu/thay đổi có sẵn và báo rõ checkpoint hoàn thành, phần chưa kiểm chứng.
