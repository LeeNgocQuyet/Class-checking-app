# M2 — Worker và job bền vững

M2 dùng một API FastAPI và một worker Python riêng, chung SQLite và thư mục media trên
cùng máy. Không cần Redis/Celery hoặc dịch vụ cloud. Chưa triển khai M1 (đánh giá model),
M3 (server/HTTPS). M5 đã bổ sung [bộ đệm thu Meet](RECORDING_BUFFER.md). M4 đã bổ sung upload tiếp tục;
xem [RESUMABLE_UPLOAD.md](RESUMABLE_UPLOAD.md). Luồng upload dưới đây mô tả endpoint multipart cũ.

## Chạy

`start-demo.ps1` khởi động API và worker ở nền, frontend ở terminal hiện tại. Ctrl+C
dừng các tiến trình do script tạo; công việc đang dở có thể được nhận lại khi lease hết hạn.

Hoặc chạy ba terminal, API/worker cùng dùng cấu hình `backend/.env`:

```powershell
# Terminal 1 — backend
cd C:\project\duan\backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — worker
cd C:\project\duan\backend
..\.venv\Scripts\python.exe -m app.worker

# Terminal 3 — frontend
cd C:\project\duan\frontend
npm.cmd run dev
```

`python -m app.worker --once` xử lý tối đa một job đến hạn rồi thoát. Khi không có job
đến hạn, lệnh thoát ngay. Xem trạng thái job để biết thành công/thất bại; mã thoát của
`--once` không phải kết quả nghiệp vụ của job.

API và worker phải cùng `DATA_DIR` (mặc định `backend/data`) và cấu hình provider.
Sau khi đổi key/model, khởi động lại cả API và worker. Đừng chạy worker cũ song song với
phiên bản mới. SQLite/WAL cần ổ đĩa local; chưa hỗ trợ database trên network share.

## Luồng và trạng thái

1. API nhận yêu cầu. Upload ghi vào file `.pending`, hoàn tất rồi đổi tên; chưa có job
   trong khi file còn đang tải lên.
2. Job + trạng thái resource được commit trong cùng transaction. API trả HTTP 202 với
   resource và `job_id`. Không chạy STT/Gemini/publish trong request nữa.
3. Worker nhận job đến hạn, tăng số lần chạy và cấp token sở hữu mới.
4. Worker chạy STT, sinh quiz hoặc xuất bản, giữ heartbeat trong một thread riêng.
5. Kết quả hợp lệ và checkpoint được lưu. Job kết thúc hoặc được lên lịch thử lại.

Job: `QUEUED → RUNNING → SUCCEEDED`; lỗi tạm thời: `RUNNING → RETRY_WAIT → RUNNING`;
lỗi vĩnh viễn hoặc hết số lần thử: `FAILED`. Resource vẫn dùng các trạng thái bài giảng,
quiz và `sync_status` đã có. Có thêm `job_status` và `retry_at` để hiển thị tiến độ.

`GET /api/jobs/{job_id}` trả loại job, target, attempts, available_at, lease_until và lỗi;
không trả token sở hữu. `GET /api/health` có `worker_online` dựa trên heartbeat gần đây,
không phải cam kết worker đang khỏe hoặc dịch vụ AI đang sẵn sàng.

## Transaction, lease và phục hồi

- SQLite WAL; các thao tác đọc–kiểm tra–ghi dùng `BEGIN IMMEDIATE` ngắn.
- Không giữ transaction trong lúc upload, gọi AI, chạy FFmpeg hay gửi HTTP portal.
- Nhận job và tăng attempts nguyên tử. Hai worker tranh cùng job chỉ một bên nhận được.
- Mỗi lần nhận có token mới. Mọi ghi resource/checkpoint trong worker kiểm tra token,
  trạng thái RUNNING và lease còn hạn bên trong transaction. Worker cũ không được ghi đè.
- Heartbeat mặc định mỗi 10 giây; lease 60 giây. Khi worker chết, worker đang hoạt động
  sẽ thu hồi job sau lease và tiếp tục dùng checkpoint. Mỗi lần bị ngắt vẫn tính một attempt.
- Nếu kết quả đã commit nhưng worker chết trước khi đánh dấu job thành công, worker mới
  nhận diện trạng thái hoàn thành thay vì gọi AI/portal lại. `published_revision` giữ liên hệ
  với bản đã xuất bản kể cả khi người dùng đóng quiz ngay sau đó.
- Restart API không làm job đang chạy thất bại. Startup chỉ nhận lại resource hoạt động
  từ phiên bản trước M2 chưa có `job_id`; không reset job đang do worker sở hữu.
- Hệ thống thực thi có thể lặp lại (at-least-once), không cam kết exactly-once với API ngoài.
  Request AI đã được provider xử lý nhưng chưa lưu response vẫn có thể tốn quota lần nữa.
- Lease bảo vệ database; không thể thu hồi một request mạng đã gửi đi. Portal dùng
  idempotency để xử lý việc gửi lặp. File chuẩn hóa là dữ liệu suy ra từ cùng bản ghi gốc.

## Idempotency

- Job có unique key `(kind, target_id, revision)`: lặp tạo quiz cho cùng bài hoặc xuất bản
  cùng revision không tạo thêm job đang hoạt động và không bỏ qua lịch chờ retry.
- Các endpoint demo, retry lecture, generate quiz và publish nhận header tùy chọn
  `Idempotency-Key` (1–128 ký tự). Cùng endpoint + key + nội dung trả resource hiện tại,
  không thực hiện lại hành động; cùng key nhưng nội dung khác trả 409.
- Khi người dùng chủ động thử lại một job FAILED, dùng key mới. Key cũ vẫn chỉ replay
  resource hiện tại, không khởi động lại job. Manual retry tái sử dụng job ID và reset attempts.
- Portal: cùng quiz ID + revision chỉ nhận cùng nội dung đã duyệt. Thay đổi metadata retry
  được chấp nhận, thay đổi nội dung bị từ chối. Không ghi đè bản đã nhận.
- M2 chưa chống trùng toàn bộ request upload mới: tải file lại tạo bài giảng mới. Khả năng
  upload tiếp tục và nhận diện từng phần đã có ở API `/api/uploads` của M4. Với endpoint cũ, nếu API chết trước khi upload được
  xác nhận 202, có thể phải tải lại; trạng thái UPLOADING không được worker tự xử lý.

## Retry và cấu hình

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| WORKER_LEASE_SECONDS | 60 | Thời hạn sở hữu job |
| WORKER_HEARTBEAT_SECONDS | 10 | Gia hạn; bắt buộc nhỏ hơn nửa lease |
| WORKER_POLL_SECONDS | 1 | Khoảng hỏi hàng đợi khi rảnh |
| JOB_MAX_ATTEMPTS | 3 | Tổng lần worker nhận job cho mỗi đợt xử lý |
| JOB_RETRY_BASE_SECONDS | 15 | Backoff ban đầu |
| JOB_RETRY_MAX_SECONDS | 300 | Trần backoff nội bộ; Retry-After từ provider có thể dài hơn |

Lỗi được đánh dấu retryable sẽ lên lịch tăng dần có jitter, không chạy vòng lặp chờ trong
worker. Lịch nằm trong database nên vẫn giữ sau restart. Lỗi key/quyền, quota ngày,
JSON/nguồn sai không tự retry. Hết attempts chuyển FAILED để kiểm tra và thử lại thủ công.

Mỗi attempt job vẫn có retry HTTP của M1. Với mặc định, một request AI logic chưa thành công
có thể được thử tối đa `JOB_MAX_ATTEMPTS × AI_MAX_ATTEMPTS = 9` lần qua một đợt job.
Checkpoint thành công không gọi lại. Pacing provider vẫn nằm trong một process; chỉ hỗ trợ
một worker khi vận hành, chưa có bộ đếm quota chia sẻ cho nhiều worker.

## Checkpoint nghiệm thu

| Checkpoint | Bằng chứng tự động |
|---|---|
| CP2.1 API tạo job, worker xử lý | HTTP 202, endpoint job; CLI demo đến portal qua HTTP local |
| CP2.2 Worker bị ngắt | Kill tiến trình thật sau đoạn STT đầu; lease hết hạn; tiến trình mới chỉ gọi đoạn thiếu |
| CP2.3 API restart | Dừng API thật, worker CLI hoàn thành; mở lại API đọc được kết quả |
| CP2.4 Không xử lý trùng | Tranh nhận job, replay key, concurrent create quiz, publication lost response |
| CP2.5 Retry và lỗi cấu hình | Lịch chờ qua restart, không bypass lịch, dừng lỗi vĩnh viễn/hết attempts |

Kiểm thử tiến trình dùng thư mục tạm và provider fixture được ghi nhãn rõ, không gửi bản ghi
người dùng tới AI. Test CLI dùng bài demo và portal HTTP ở cổng localhost tạm. Chưa đánh giá
chất lượng bằng model thật. Chưa có tự dọn cache/job history, scheduler vận hành hệ điều hành,
giám sát production hoặc phục hồi mất ổ đĩa; các việc đó cần kế hoạch vận hành tiếp theo.
