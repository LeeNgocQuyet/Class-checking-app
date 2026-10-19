# LectureFlow

Hệ thống hỗ trợ giảng viên chuyển nội dung bài giảng thành câu hỏi có nguồn, kiểm duyệt và gửi sang portal demo.

Hiện trạng môi trường local/Azure và tiến độ: [CURRENT_STATE.md](docs/CURRENT_STATE.md).
Hướng dẫn vận hành VM hiện có: [AZURE_RUNBOOK.md](docs/AZURE_RUNBOOK.md).
Đối chiếu các tài liệu này trước khi áp dụng hướng dẫn hoặc kế hoạch triển khai cũ.

## Chạy trên Windows

Yêu cầu Node.js 20.9+ và Python 3.11+. Môi trường hiện tại đã dùng Node 24 / Python 3.14.

```powershell
cd C:\project\duan
.\setup.ps1
```

Mở http://127.0.0.1:3000. Portal: http://127.0.0.1:3000/portal. API docs: http://127.0.0.1:8000/docs.
Trước lần chạy đầu, tạo tài khoản quản trị (mật khẩu được nhập kín, tối thiểu 12 ký tự):

```powershell
cd C:\project\duan\backend
..\.venv\Scripts\python.exe -m app.auth create-user --email ban@example.com --role admin
cd ..
.\start-demo.ps1
```

Để thêm người dùng thường, chạy cùng lệnh với `--role user` và email khác. Dữ liệu cũ chưa có chủ sở hữu sẽ được gán cho tài khoản admin đầu tiên. Mỗi người dùng chỉ thấy bài giảng, quiz, job, audio, upload và portal demo của mình; admin thấy tất cả. `course` vẫn chỉ là nhãn văn bản, không có bảng khóa học hay phân quyền theo lớp.
Người vận hành có thể đặt lại mật khẩu bằng `python -m app.auth set-password --email ...` hoặc khóa tài khoản bằng `python -m app.auth disable-user --email ...`; cả hai thao tác đều thu hồi phiên đang đăng nhập. Không thể khóa admin cuối cùng.
Chi tiết về quyền, phiên và bản ghi lưu trong trình duyệt: [Tài khoản và quyền truy cập](docs/AUTH.md).
Script khởi động cả API và worker. Nếu chính sách PowerShell chặn script, chạy riêng ba terminal:

```powershell
cd C:\project\duan\backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```powershell
cd C:\project\duan\backend
..\.venv\Scripts\python.exe -m app.worker
```

```powershell
cd C:\project\duan\frontend
npm.cmd run dev
```

## Cấu hình AI thật

Sao chép `backend/.env.example` thành `backend/.env` nếu chưa có. Nhập `GROQ_API_KEY` và `GEMINI_API_KEY` trên máy, rồi khởi động lại API và worker. Không đưa key vào frontend hoặc commit.

- Groq key: https://console.groq.com/keys — Whisper large v3, giữ nguyên tiếng Việt/Anh, trả timestamp.
- Gemini key: https://aistudio.google.com/api-keys — chọn model có free quota trong tài khoản.
- `GEMINI_MODEL` mặc định `gemini-2.5-flash`, có thể đổi theo quyền truy cập thực tế. Không đảm bảo quota, cần thử một bài ngắn trước demo.
- Không cần bật billing để thử model có free tier. Dữ liệu free tier Gemini có thể dùng cải thiện sản phẩm; chỉ dùng nội dung được phép gửi đến nhà cung cấp.

Khi thiếu key hoặc hết quota, ứng dụng hiển thị lỗi và cho thử lại. Không âm thầm tạo kết quả mẫu từ file thật.

Cấu hình được kiểm tra khi khởi động. Có retry hữu hạn, giới hạn tốc độ gọi và checkpoint
STT/quiz để lần thử lại dùng các phần đã hoàn thành. Xem [cấu hình và độ bền AI](docs/AI_RELIABILITY.md)
để đặt ngân sách token, số câu, giới hạn upload và địa chỉ backend.

## Demo không cần key

1. Chọn **Khám phá bài mẫu**. Đây là transcript và câu hỏi cố định về HTTP, luôn có nhãn minh họa.
2. Chọn **Tạo 5 câu hỏi**.
3. Đối chiếu transcript, chỉnh câu hỏi/đáp án/lời giải/độ khó/nguồn, thêm hoặc xóa câu.
4. Lưu, bắt đầu duyệt, phê duyệt, xuất bản.
5. Mở portal để thấy bộ câu hỏi được nhận qua HTTP. Portal là màn hình quản trị, có đáp án; không phải giao diện làm bài của sinh viên.

## Thu Google Meet trên Chrome

1. Mở Meet trong một tab Chrome; thông báo cho người tham gia rằng sẽ thu bài giảng.
2. Mở LectureFlow trong tab khác, chọn **Thu từ Google Meet**.
3. Chọn tab Meet và bật **Share tab audio / Chia sẻ âm thanh tab**.
4. Cho phép microphone nếu chọn thu thêm giọng giảng viên. Dùng tai nghe hạn chế tiếng vọng.
5. Bấm **Dừng và xử lý**. Audio WebM được gửi lên backend; có liên kết tải bản ghi dự phòng nếu upload lỗi.

Bản đầu xử lý sau khi dừng, không tạo transcript trực tiếp trong lúc thu. Tối đa 10 phút mỗi lần thu; upload tối đa 250 MB. Có thể tải MP3/MP4/WAV/M4A/WebM thay thế. Chỉ chọn microphone nếu muốn ghi nó; tắt checkbox không ảnh hưởng mic đang dùng trong Meet.

Upload hiện chia thành phần 1 MiB có checksum, hiển thị tiến độ và cho tạm dừng.
Sau mất mạng/reload, chọn lại cùng file, tiêu đề, môn học và chế độ để tiếp tục
trong 7 ngày. Hoàn tất lại không tạo trùng bài giảng. Xem [M4 — upload tiếp tục](docs/RESUMABLE_UPLOAD.md)
để biết giới hạn, dọn file tạm và các bước nghiệm thu trên Ubuntu.

M5 lưu các đoạn thu Meet vào IndexedDB. Sau reload, mở **Bản ghi lưu trên trình duyệt**
để tải bản dự phòng hoặc khôi phục và gửi lên với metadata cũ. Bản ghi giữ lại sau
upload cho đến khi bạn xóa; bản bị ngắt có thể thiếu đoạn cuối. Xem
[M5 — bộ đệm bản ghi](docs/RECORDING_BUFFER.md), đặc biệt lưu ý dữ liệu browser
không tự chuyển từ Windows sang Ubuntu.

## Kiến trúc và trạng thái

`frontend/features/lecture` quản lý capture; `frontend/features/quiz` quản lý kiểm duyệt. Next.js proxy `/api` đến FastAPI, không chứa key.

`backend/app/domain.py`: Pydantic models và Protocol cho STT, QuizGenerator, LearningPlatformGateway.
`services.py`: orchestration, revision, source validation, approval, publication.
`repositories.py`: SQLite persistence. `infrastructure.py`: FFmpeg, Groq, Gemini, HTTP adapter và fixture providers.
`main.py`: cấu hình ứng dụng và API endpoints.

`config.py`: cấu hình tập trung. `ai_http.py`: retry/pacing. `checkpoints.py`: cache STT.
`quiz_planning.py`: chia transcript theo ngân sách và cache nhóm câu hỏi hợp lệ.

`job_service.py`: nhận yêu cầu bền vững/idempotency. `job_repository.py`: nhận job, lease và heartbeat.
`worker.py`: tiến trình chạy STT, quiz và publish. API trả HTTP 202 kèm `job_id`;
theo dõi tại `/api/jobs/{job_id}`. Xem [M2 — worker bền vững](docs/DURABLE_WORKER.md).

Media → FFmpeg (mono 16 kHz, đoạn khoảng 90 giây) → Groq transcript có offset → Gemini JSON có source IDs → validation → review → approve → HTTP portal.

Quiz: DRAFT → UNDER_REVIEW → APPROVED → PUBLISHED → CLOSED. Reject trả về DRAFT. Sửa nội dung tăng revision, xóa approval và về UNDER_REVIEW. Quiz đã publish không cho sửa. Trạng thái sync độc lập: NOT_SYNCED / SYNCING / SYNCED / FAILED. Idempotency portal theo quiz ID + revision, retry sau mất response không tạo trùng.

SQLite lưu trong `backend/data/lectureflow.sqlite`, bản ghi ở `backend/data/media`. Dữ liệu và lịch retry vẫn còn sau restart. Worker nhận lại job bị ngắt khi lease hết hạn, tái sử dụng checkpoint đã lưu; số lần thử có giới hạn.

## Kiểm tra

```powershell
cd C:\project\duan\backend
..\.venv\Scripts\python.exe -m pytest tests -q
cd ..\frontend
npm.cmd run build
```

## Giới hạn đã biết

- Một tiến trình API và một worker riêng trên máy local. Có tài khoản `user`/`admin` và quyền sở hữu theo bài giảng; chưa có SSO hoặc quản lý lớp học. Chỉ bind localhost; chưa sẵn sàng public.
- Hàng đợi bền vững dùng SQLite local; chưa hỗ trợ vận hành nhiều worker với quota chia sẻ. Upload hỗ trợ tiếp tục; capture phục hồi được các đoạn đã commit IndexedDB, chưa bảo đảm giữ đoạn cuối khi browser crash.
- Source ID hợp lệ không chứng minh ngữ nghĩa câu hỏi đúng; giảng viên phải kiểm tra.
- Chunk audio 90 giây chưa có overlap, câu nói tại ranh giới có thể bị cắt. Chưa diarization, PDF/slide, analytics hoặc lịch sinh quiz.
- Portal mô phỏng cùng backend nhưng giao tiếp qua HTTP và interface riêng. Đóng quiz là trạng thái nội bộ, chưa đồng bộ đóng sang portal.
- Capture cần kiểm tra trực tiếp trên Chrome với quyền chia sẻ âm thanh/microphone. AI thật cần key và quota; các test tự động không chứng minh chất lượng STT/LLM.

Xem `docs/DEMO.md` để chuẩn bị buổi trình diễn.

## Chỉnh text giao diện

Mở `frontend/content/vi.ts` trong VS Code. Đây là nơi quản lý chữ hiển thị của frontend:

- `common`: tên thương hiệu, Workspace, thông báo đang tải dùng chung.
- `home`: trang chính, sidebar, hướng dẫn và hộp thoại thêm bài giảng.
- `portal`: màn hình nhận quiz.
- `metadata`: tiêu đề tab trình duyệt và mô tả trang.
- `capture`: thu âm và các thông báo lỗi thu âm.
- `review`: chỉnh sửa, kiểm duyệt và xuất bản câu hỏi.
- `api`: nhãn trạng thái và thông báo lỗi dự phòng phía frontend.

Ví dụ đổi `home.addLecture` từ `"Thêm buổi học"` thành `"Thêm bài giảng"`, lưu bằng Ctrl + S và xem trang đang chạy với `npm.cmd run dev`.

Page/component gọi text qua đối tượng có kiểu TypeScript:

```tsx
import { vi } from '@/content/vi';

<button>{vi.home.addLecture}</button>
<span>{vi.home.lectureCount(3)}</span>
```

Text có giá trị thay đổi dùng hàm nhận tham số, ví dụ `lectureCount(3)` trả về `3 buổi học`. Khi thêm text mới, thêm khóa có tên diễn tả ý nghĩa trong nhóm tương ứng rồi gọi từ component. Một số đoạn chia thành nhiều khóa để giữ thẻ xuống dòng hoặc phần nhấn mạnh của giao diện.

File này quản lý text tĩnh và nội dung mặc định của form; transcript, câu hỏi đã lưu, tiến độ và lỗi trả về từ backend vẫn lấy từ API. Các mã như `APPROVED`, đường dẫn API và quy tắc phê duyệt không phải text giao diện. Đây là catalog tiếng Việt, chưa có chức năng chuyển ngôn ngữ.

## Kiến trúc frontend MVVM

Frontend đã tách Model (`frontend/models`), View (`*View.tsx`) và ViewModel (`use*ViewModel.ts`) cho trang chính, thu âm, kiểm duyệt và portal. Các file route trong `app` ghép màn hình; text tiếp tục ở `content/vi.ts`.

Xem [hướng dẫn frontend MVVM](docs/FRONTEND-MVVM.md) để biết vai trò từng file, luồng dữ liệu và cách chỉnh UI/logic. Chạy `npm.cmd test` trong `frontend` để kiểm tra Model và ViewModel.
