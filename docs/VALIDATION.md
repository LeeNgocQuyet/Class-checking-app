# Validation — 13/09/2026

- Production build Next.js 16.3.5 thành công, gồm kiểm tra TypeScript.
- 11 tests backend thành công: state transitions, stale revisions, approval invalidation, invalid source, duplicate answers, lost-response publish retry, FFmpeg chunking, API validation, actual WAV upload with explicit missing-key error, empty/unsupported files.
- Có hai deprecation warnings từ Starlette test client, không có test failure.
- Kiểm tra UI thủ công bằng browser: dashboard, demo transcript, generate 5 questions, sửa câu đầu, bấm nguồn, lưu, approve, publish, xác nhận portal nhận phiên bản đã sửa.
- Chạy script start-demo.ps1 -Production thành công. Dữ liệu mẫu tồn tại sau restart.
- Đã xem giao diện dashboard, portal và modal thu Meet trên desktop.
- Chưa kiểm thử Google Meet thực tế với quyền thu âm; chưa có video người dùng và API keys. Không coi fixture là chứng minh độ chính xác STT/LLM.
