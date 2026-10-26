# Bàn giao Ubuntu — lịch sử và điểm tiếp tục

Cập nhật đối chiếu: 27/10/2026. Bản bàn giao gốc được lập ngày 22/09/2026.

> Tài liệu này giữ bối cảnh lịch sử, không thay thế hiện trạng hoặc hướng dẫn vận
> hành. Trước khi tiếp tục, đọc [CURRENT_STATE.md](CURRENT_STATE.md),
> [AZURE_RUNBOOK.md](AZURE_RUNBOOK.md) và [AGENTS.md](../AGENTS.md).
> Không áp dụng kế hoạch Docker cũ như một yêu cầu triển khai hiện tại.

## Điểm tiếp tục ngày 27/10/2026

Nguồn xác nhận được phân biệt theo môi trường:

| Môi trường | Bằng chứng | Giới hạn |
|---|---|---|
| Windows | Checkout `codex/ui-cleanup`, HEAD `6a6a5eb`; đã tích hợp main có auth bằng merge `d127be7` | Các commit mới chưa nằm trong nhánh UI trên GitHub tại lần đối chiếu |
| GitHub | API xác nhận PR [#10](https://github.com/LeeNgocQuyet/Class-checking-app/pull/10) đang mở từ `codex/ui-cleanup` (`f51cada`) vào `main` (`0db9b26`), `mergeable=false` | Tạo PR chưa đưa các commit local lên GitHub; phải kiểm tra lại sau khi cập nhật nhánh |
| Azure VM | Đầu ra SSH do người dùng gửi: checkout `main` tại `49ce107`, ngày 22/09; API, worker, frontend và Caddy đều `active` | Chưa đối chiếu revision thực tế của tiến trình hoặc frontend build; `active` không chứng minh luồng ứng dụng hoạt động |

VM `lectureflow-vm` đã tồn tại; không cần thuê VPS mới để tiếp tục. Repo trên VM
là `/home/azureuser/Class-checking-app`. API và worker chạy dưới user `azureuser`
từ thư mục `backend`; frontend cùng user từ thư mục `frontend`.

`git status --short` trên VM liệt kê ba file untracked `backend/--host`,
`backend/--port`, `backend/--root-path`. Chưa biết nội dung; giữ nguyên, không
chạy `git clean` hoặc reset để làm sạch. Đầu ra được gửi chưa xác nhận ExecStart,
virtualenv, env file hay DATA_DIR thực tế của từng dịch vụ.

GitHub main đã có đăng nhập, vai trò user/admin, session, CSRF và quyền sở hữu dữ
liệu từ PR #9. HEAD checkout VM được báo cáo ở trước phần auth; chưa đủ bằng chứng
để kết luận hành vi của các tiến trình đang chạy. Không tắt hoặc bỏ qua auth khi
nâng cấp. Xem [AUTH.md](AUTH.md) của đúng phiên bản sẽ triển khai.

## Trình tự tiếp tục cập nhật

1. Đối chiếu local, nhánh nguồn PR và main mới nhất. Giữ các thay đổi UI và tài
   liệu đang có. Giải quyết conflict theo nội dung, giữ cả auth và các cải tiến
   upload/capture; không chọn toàn bộ một phía một cách máy móc.
2. Đưa các commit cần triển khai lên nhánh nguồn, kiểm tra lại diff và trạng thái
   PR #10. Chỉ cập nhật VM từ main sau khi PR đã merge và đã xác định commit đích.
3. Trên VM, xác nhận ExecStart, Python/Node, env file, DATA_DIR chung API/worker,
   Caddy routing và build đang phục vụ theo [AZURE_RUNBOOK.md](AZURE_RUNBOOK.md).
   Không gửi nội dung `.env`, mật khẩu hoặc key lên Git/chat.
4. Ghi commit cũ, chuẩn bị rollback và sao lưu SQLite nhất quán cùng media trước
   khi code mới mở/migrate database. Tính đến WAL và các tiến trình đang ghi;
   không coi việc copy riêng file `.sqlite` đang chạy là backup đã kiểm chứng.
5. Lấy code bằng fast-forward khi Git cho phép; nếu có divergence/thay đổi cục bộ,
   dừng để đối chiếu thay vì reset. Giữ `.env`, database, media và file untracked.
   Cài dependency/build theo đúng đường dẫn đã xác minh; không dùng `.venv`,
   `node_modules` hoặc `.next` sao chép từ Windows.
6. Chuẩn bị tài khoản admin bằng CLI của bản mới, dùng đúng cấu hình và database
   mà dịch vụ sử dụng. Admin đầu tiên nhận dữ liệu cũ chưa có chủ sở hữu; kiểm
   tra đăng nhập và quyền dữ liệu sau cập nhật. Xem [AUTH.md](AUTH.md).
7. Restart dịch vụ khi đã sẵn sàng, kiểm tra health trực tiếp và qua Caddy, worker,
   đăng nhập, UI và dữ liệu cũ. Chạy audio thật được phép sử dụng qua upload →
   transcript → MCQ → sửa/duyệt → publish; kiểm tra retry không tạo bản xuất bản trùng.

Đây là trình tự chuẩn bị, chưa phải xác nhận đã push, merge, backup, build hoặc
restart VM. Lệnh cài/build/restart cụ thể cần dựa trên cấu hình systemd thực tế.

Domain/HTTPS, Chrome capture qua địa chỉ truy cập thật, backup/restore và rollback
vẫn cần nghiệm thu. Theo báo cáo ngày 19/10 VM đang dùng HTTP public qua Caddy;
chưa có bằng chứng mới thay thế thông tin này. Khi có HTTPS, đối chiếu cookie
secure và frontend origins theo [AUTH.md](AUTH.md). Không tự chuyển hệ thống sang
Docker hoặc mở rộng thành production trong bước cập nhật này.

## Các phần đã triển khai trong mã nguồn

LectureFlow hỗ trợ thu tab Chrome/Meet hoặc upload media → STT → MCQ có source
IDs → giảng viên chỉnh sửa, phê duyệt → xuất bản sang mock portal.

- M1: đã có cấu hình AI, retry hữu hạn, pacing, checkpoint STT và ngân sách token/
  cache quiz. Đánh giá chất lượng và chọn model bằng bài giảng thật còn cần làm;
  không coi cấu hình key hoặc test fixture là bằng chứng AI hoạt động thật.
- M2: hàng đợi SQLite bền vững, worker riêng, lease/heartbeat và retry publication
  có idempotency. Xem [DURABLE_WORKER.md](DURABLE_WORKER.md).
- M4: upload theo phần, checksum, pause/resume, hoàn tất idempotent và công cụ dọn
  phần tạm. Xem [RESUMABLE_UPLOAD.md](RESUMABLE_UPLOAD.md).
- M5: lưu đoạn capture bằng IndexedDB, khôi phục/tải về, Web Locks và xóa có xác
  nhận. Xem [RECORDING_BUFFER.md](RECORDING_BUFFER.md).
- Auth: đã có trên main. UI mới trên local đã tích hợp auth và cải thiện điều
  hướng, bộ lọc, bản nháp và kiểm duyệt; xem [UI_REVIEW.md](UI_REVIEW.md).

Kết quả được ghi ngày 19/10 trên Windows sau tích hợp auth: 76 backend tests,
50 frontend tests và production build/TypeScript đạt. Đây là kết quả lịch sử,
không phải test chạy lại ngày 27/10 hoặc nghiệm thu Azure. Mốc 70/38 là trước
khi tích hợp auth; mốc M2 59/17 còn cũ hơn. Xem [VALIDATION.md](VALIDATION.md).

Không có tích hợp trường thật. Không âm thầm dùng fixture thay nội dung upload.
Routes chỉ kiểm tra transport; services giữ workflow và approval/revision/source/
publication rules; adapter AI/portal triển khai domain interfaces. Key ở backend.

## Bối cảnh bàn giao cũ tháng 09/2026

Lúc đầu người dùng dự định chuyển Windows sang Ubuntu dual boot và cân nhắc một
VPS với Docker Compose, gồm Caddy, Next.js, FastAPI và một worker, dùng SQLite/
media trên cùng host. CP3.1–CP3.2 đề xuất đóng gói và phục hồi container; CP3.3 là
HTTPS/capture; CP3.4 là backup/restore. Kế hoạch đó chưa phải bằng chứng đã triển
khai Docker và đã được điều chỉnh sau khi ghi nhận Azure systemd/Caddy đang có.
Không cần dựng lại M4/M5 hoặc tự tạo nhánh `codex/m3-ubuntu` theo prompt cũ.

Khi chuyển máy, IndexedDB gắn với origin/profile trình duyệt và không tự chuyển
Windows → Ubuntu hoặc lên cloud. Xuất file bản ghi cần giữ trước khi đổi môi
trường. Nếu chuyển dữ liệu backend, sao lưu nhất quán và kiểm tra đường dẫn tuyệt
đối trong database/config; không mặc định dữ liệu portable. Chỉ rõ demo fixture
nếu dùng để smoke test, không dùng nó thay nghiệm thu audio thật.

## Context cho phiên tiếp theo

> Tôi tiếp tục cập nhật LectureFlow trên Azure VM Ubuntu đang chạy API, worker,
> frontend và Caddy qua systemd. Đọc AGENTS.md, CURRENT_STATE.md và AZURE_RUNBOOK.md
> trước; UBUNTU_HANDOFF.md là bối cảnh lịch sử. Theo đầu ra SSH ngày 27/10, checkout
> VM ở main 49ce107; revision tiến trình/build chưa xác minh. PR #10 ui-cleanup →
> main đã được tạo; kiểm tra lại head/base, conflict và commit local chưa push.
> Giữ UI, auth, .env và dữ liệu; đối chiếu cấu hình, backup/rollback trước cập nhật.
> Không tự chuyển Docker hoặc giả định test Windows chứng minh Azure hoạt động.
