# Giai đoạn 1 — 19/10/2026

- Kiểm tra trên Windows, nhánh `codex/meet-recording-buffer`, Node.js 24.21.0,
  Python 3.14.7 và Next.js 16.3.5.
- Backend: `..\.venv\Scripts\python.exe -m pytest tests -q` trong `backend`:
  **70 passed**, 2 deprecation warnings từ Starlette/httpx và AnyIO.
- Frontend: `npm.cmd test` trong `frontend`: **38 passed**, 9 test files.
- `npm.cmd run typecheck` và `npm.cmd run build` trong `frontend`: đạt.
  Build tạo thành công các route `/`, `/_not-found` và `/portal`.
- Lần rà soát trước bị giới hạn sandbox: Python không truy cập được thư mục tạm,
  Vitest gặp `spawn EPERM`. Chạy test/build ngoài sandbox đã thành công với cấu
  hình hiện có; không cần sửa mã ứng dụng hoặc dependency để xử lý các lỗi này.
- Các kiểm thử bao gồm approval/revision/source validation, retry xuất bản không
  trùng, phục hồi worker sau khi tiến trình bị dừng, upload tiếp tục và bộ đệm
  bản ghi IndexedDB. Provider/MediaRecorder fixture chỉ dùng trong kiểm thử;
  kết quả không chứng minh chất lượng AI hoặc âm thanh Chrome/Meet thực tế.
- Chưa nghiệm thu Chrome/Meet, gọi AI thật, Ubuntu, Docker/Compose hoặc deploy.
  Bước tiếp theo là nghiệm thu luồng với bài giảng thật theo giai đoạn 2.

# M2 durable worker — 21/09/2026

- 59 backend tests passed, including transaction rollback, concurrent claims, lease fencing,
  bounded crash/retry attempts, command idempotency, publication lost response and immutable revisions.
- Process test kills a real worker after an STT checkpoint, verifies heartbeat while the provider
  is blocked, waits for lease expiry and recovers only the missing chunk in a fresh process.
- CLI test stops the actual API process while `python -m app.worker --once` completes demo jobs;
  restarts API and publishes through HTTP to an isolated local portal.
- 17 frontend tests passed; Next.js production build/TypeScript passed.
- `start-demo.ps1` parsed successfully. Whole launcher was not run against the user's active ports;
  process behavior was tested with isolated directories/ports instead.
- Existing two Starlette test-client deprecation warnings remain. No live model benchmark,
  university integration or deployment was performed. See [DURABLE_WORKER.md](DURABLE_WORKER.md).

# AI reliability / quota — 18/09/2026

- 40 backend tests passed. Added settings precedence/redaction, bounded retry and pacing,
  Retry-After/daily quota handling, multipart replay, STT checkpoint recovery and cache
  invalidation, actual WAV offsets, token grouping, oversized sources, quiz checkpoints,
  malformed/truncated/source-invalid output, duplicate questions and structured API errors.
- Existing approval, revision, publication retry, playback and real WAV upload tests pass.
- `npm.cmd run build` passed, including TypeScript and static page generation.
- Two existing Starlette test-client deprecation warnings remain.
- AI failure tests use HTTPX MockTransport. No live Groq/Gemini quality benchmark or
  browser capture test was performed in this change; default models are unchanged.
- See [AI_RELIABILITY.md](AI_RELIABILITY.md) for configuration, cache behavior and limitations.

# Validation — 13/09/2026

- Production build Next.js 16.3.5 thành công, gồm kiểm tra TypeScript.
- 11 tests backend thành công: state transitions, stale revisions, approval invalidation, invalid source, duplicate answers, lost-response publish retry, FFmpeg chunking, API validation, actual WAV upload with explicit missing-key error, empty/unsupported files.
- Có hai deprecation warnings từ Starlette test client, không có test failure.
- Kiểm tra UI thủ công bằng browser: dashboard, demo transcript, generate 5 questions, sửa câu đầu, bấm nguồn, lưu, approve, publish, xác nhận portal nhận phiên bản đã sửa.
- Chạy script start-demo.ps1 -Production thành công. Dữ liệu mẫu tồn tại sau restart.
- Đã xem giao diện dashboard, portal và modal thu Meet trên desktop.
- Chưa kiểm thử Google Meet thực tế với quyền thu âm; chưa có video người dùng và API keys. Không coi fixture là chứng minh độ chính xác STT/LLM.
