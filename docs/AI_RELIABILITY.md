# Cấu hình và độ bền AI — bước 1–2

Tài liệu mô tả cơ chế AI của bước 1–2. M2 đã thay BackgroundTasks bằng worker độc lập
và hàng đợi SQLite; xem [DURABLE_WORKER.md](DURABLE_WORKER.md) để chạy hệ thống hiện tại.
Chưa có upload tiếp tục, triển khai server hoặc đổi model mặc định.

## Cấu hình

Backend đọc `.env` một lần khi khởi động; biến môi trường hệ điều hành được ưu tiên.
Pydantic kiểm tra kiểu, khoảng giá trị và tổng ngân sách input/output.
Không cần thêm dependency: dùng Pydantic và python-dotenv đã có.
Thiếu key không ngăn mở demo, nhưng AI thật trả lỗi rõ ràng.

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| GEMINI_MODEL | gemini-2.5-flash | Giữ model hiện tại đến khi có đánh giá thực tế |
| GROQ_STT_MODEL | whisper-large-v3 | Model nhận dạng giọng nói |
| CONNECT_TIMEOUT / READ_TIMEOUT | 10 / 180 | Timeout kết nối/đọc, giây, cho mỗi lần gọi |
| AI_MAX_ATTEMPTS | 3 | Tổng số lần gọi, gồm lần đầu |
| AI_MAX_WAIT_SECONDS | 30 | Tổng thời gian chờ pacing/retry cho một request logic; không gồm thời gian mạng |
| GROQ_MIN_INTERVAL / GEMINI_MIN_INTERVAL | 2 / 6 | Khoảng cách tối thiểu giữa các lần gọi cùng adapter, giây |
| QUIZ_INPUT_TOKENS | 12000 | Ngân sách ước lượng bảo thủ, gồm prompt/schema và metadata nguồn |
| QUIZ_OUTPUT_TOKENS | 4096 | maxOutputTokens gửi cho Gemini |
| QUIZ_CONTEXT_TOKENS | 32768 | Trần cấu hình để kiểm tra input + output; phải khớp khả năng model được chọn |
| QUIZ_QUESTION_COUNT | 5 | Số câu cho dữ liệu thật, 1–20; fixture demo luôn có 5 câu |
| QUIZ_MAX_GROUPS | 20 | Số nhóm transcript tối đa trước khi từ chối, không gọi AI |
| UPLOAD_MAX_MB | 250 | Giới hạn backend, 1–250 MB; UI đọc từ health |
| FRONTEND_ORIGINS | localhost và 127.0.0.1:3000 | Origin được phép, phân cách bằng dấu phẩy |
| PORTAL_URL / PORTAL_TOKEN | Xem .env.example | Cấu hình portal demo |

Frontend nhận `BACKEND_URL` từ môi trường build, mặc định http://127.0.0.1:8000.
Sau khi đổi rewrite URL cần build/restart frontend. Không dùng NEXT_PUBLIC cho key.

## Token và quota

- Ước lượng bằng số byte UTF-8 của payload JSON + 256 dự phòng. Đây không phải tokenizer
  chính thức; cố ý bảo thủ để giảm nguy cơ vượt context, có thể tạo nhiều nhóm hơn cần thiết.
- Gom đoạn liên tiếp; đoạn quá dài được chia text, giữ ID/timestamp gốc (không bịa timestamp mới).
- Mỗi nhóm ít nhất một câu; số câu còn lại phân bổ gần theo độ dài nội dung.
  Khi số nhóm lớn hơn số câu yêu cầu, tạo ứng viên từ mọi nhóm rồi chọn trải đều theo thứ tự.
  Năm câu không đảm bảo kiểm tra được toàn bộ mọi chủ đề của bài dài.
- Gọi nhóm tuần tự. Tổng request sinh câu hỏi tối đa mỗi lượt là số nhóm × AI_MAX_ATTEMPTS.
  Không thêm request tóm tắt, sửa JSON hoặc tự đổi model.
- Kiểm tra số câu, schema, source IDs trong đúng nhóm và câu trùng sau chuẩn hóa văn bản.
  Chưa có kiểm tra trùng ngữ nghĩa hoặc tự xác minh đáp án.
- Pacing trong bộ nhớ không phải bộ đếm quota RPM/TPM/RPD của nhà cung cấp. Phải điều chỉnh
  cấu hình theo quota tài khoản; restart hoặc nhiều process sẽ không chia sẻ giới hạn này.
- 401/403 và lỗi request không retry. Timeout/lỗi kết nối/408/500/502/503/504 retry hữu hạn.
  429 chỉ tự retry khi có thời gian chờ rõ ràng; quota ngày được nhận diện từ metadata quota.
  Không suy diễn mọi 429 là hết hạn mức ngày. Chờ quá lâu thì báo lỗi để thử lại thủ công.
- Tôn trọng Retry-After dạng số giây hoặc HTTP date và Gemini RetryInfo.
  Backoff tăng dần kèm jitter; cooldown có hiệu lực với các request tiếp theo cùng adapter.

## Checkpoint

SQLite tự bổ sung bảng `ai_cache`; không xóa dữ liệu cũ.

- STT: khóa SHA-256 từ nội dung WAV, offset, provider/model, phiên bản prompt và xử lý audio.
  Lưu kết quả mỗi đoạn thành công; lần retry chỉ gọi các đoạn còn thiếu.
  Offset được cộng theo số mẫu WAV thực tế, không dùng i × 90.
- Quiz: khóa từ transcript đầy đủ, nhóm, số câu, model, prompt/schema/planner version,
  giới hạn output. Chỉ lưu nhóm hợp lệ. Đổi model, nội dung, prompt hoặc output làm mất hiệu lực cache tương ứng.
- Nhóm trùng câu bị loại khỏi cache để lần retry có thể tạo lại; các nhóm trước vẫn còn.
- Lỗi không được cache như kết quả thành công. Kết quả mock chỉ có trong luồng demo rõ nhãn.
- Checkpoint chỉ phục hồi phần đã commit SQLite. Nếu nhà cung cấp đã xử lý nhưng response
  bị mất hoặc tiến trình chết trước khi lưu, lần thử lại vẫn có thể tiêu tốn quota lần nữa.
- Cache chứa dữ liệu bài giảng, nằm trong database bị gitignore. Chưa có chính sách tự hết hạn;
  cần tính dung lượng/retention ở giai đoạn vận hành server.

Từ M2, worker tự nhận lại job bị ngắt sau lease và dùng checkpoint. Lỗi tạm thời có lịch retry
bền vững; lỗi key/quota ngày và hết số lần thử vẫn cần người dùng kiểm tra và thử lại.

## Theo dõi và kiểm thử

Log JSON của logger `lectureflow` ghi ID bài/quiz, ID lần xử lý, provider/model, số lần gọi,
thời gian, mã lỗi, cache hit và token usage khi Gemini trả về. Không ghi audio, prompt,
transcript, API key hay response lỗi nguyên văn.

Chạy từ `backend`:

```powershell
..\.venv\Scripts\python.exe -m pytest tests -q
```

Chạy từ `frontend`:

```powershell
npm.cmd run build
```

Test HTTPX dùng MockTransport để chủ động tạo timeout, 429, lỗi quyền, 503 và JSON sai.
Các test này kiểm tra cơ chế phục hồi, không đánh giá chất lượng AI.

Để chọn model nhẹ: dùng cùng một bản ghi được phép xử lý, cùng số câu; ghi lại model,
token, thời gian, số lỗi, độ đúng đáp án và mức độ nguồn hỗ trợ câu hỏi. Chỉ đổi mặc định
sau khi so sánh thực tế. Không đưa API key hoặc nội dung bản ghi vào Git.
