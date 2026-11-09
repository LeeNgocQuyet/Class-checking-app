# Ghi chú trao đổi với giảng viên — vận hành, đăng nhập và dữ liệu

Ngày: 27/10/2026. Người dùng yêu cầu lưu tiến độ để trao đổi với giảng viên trước
khi tiếp tục. Không tạo thêm tài nguyên Azure hoặc thiết lập Blob Storage trong
bước ghi nhận này. Hiện trạng vận hành chi tiết: [CURRENT_STATE.md](CURRENT_STATE.md).

## 1. Phạm vi đã xác nhận

LectureFlow hỗ trợ giảng viên thu tab Chrome/Meet hoặc upload media, chuyển thành
transcript, sinh MCQ có nguồn, sửa/duyệt và xuất bản sang portal mô phỏng. Chưa có
luồng sinh viên làm bài/chấm điểm hoặc tích hợp trường thật. Phạm vi tính năng
giữ nguyên; hướng mở rộng được quan tâm là vận hành một VM và tìm hiểu cloud.

## 2. Vận hành đã có bằng chứng

Nguồn là đầu ra SSH và xác nhận người dùng trong hội thoại, không phải agent
trực tiếp SSH hoặc nghiệm thu toàn bộ dịch vụ.

- VM Azure Ubuntu chạy API, worker, frontend và Caddy bằng systemd; checkout VM
  `main` tại `8c7fa8c`, đã build Next.js/TypeScript thành công.
- Website: https://lectureflow.centralindia.cloudapp.azure.com . DNS trỏ đúng
  Public IP tại lần đối chiếu; Caddy 2.6.2 đã cấp chứng chỉ. Người dùng xác nhận
  truy cập HTTPS từ bên ngoài; curl HTTPS health trả `ok=true`, `worker_online=true`.
- Có tài khoản admin, đã xác nhận đăng nhập trước bước chuyển HTTPS. Người dùng
  đã thực hiện sửa cấu hình HTTPS/restart API/worker; chưa gửi xác nhận riêng việc
  đăng nhập lại qua hostname HTTPS hoặc đầu ra Set-Cookie chứng minh Secure.
- API/worker/frontend có `Restart=always`, 5 giây; Caddy đã đổi thành
  `Restart=on-failure`, 5 giây. Cả bốn dịch vụ `active` và `enabled`.
- Đã hướng dẫn journald persistent, SystemMaxUse=300M, RuntimeMaxUse=100M,
  MaxRetentionSec=14day; journald active. Chưa có đầu ra cấu hình hợp nhất để
  chứng minh các giá trị retention hiệu lực. Không mặc định giữ đủ 14 ngày khi
  dung lượng đạt giới hạn sớm. Lệnh flush đã được yêu cầu chạy lại do bản dán bị dính.
- Đã tạo backup thủ công sau khi dừng API/worker: SQLite và `.env` trong archive
  dưới `~/lectureflow-backups/<timestamp>/`; hướng dẫn bật lại API/worker.
  Đã giải nén sang `restore-check` riêng và SQLite `PRAGMA integrity_check`
  trả `[('ok',)]`. Đây là kiểm tra toàn vẹn DB, chưa phải restore toàn ứng dụng.
- Chưa có backup tự động, bản sao ngoài VM, alert/monitoring tự động hoặc quy
  trình update/rollback đã diễn tập. Chưa nghiệm thu AI/upload/capture thật sau cập nhật.

## 3. Đề xuất Blob Storage — chưa triển khai/chưa duyệt chi phí

Người dùng chọn tìm hiểu Azure Blob Storage nhưng yêu cầu xem chi phí trước.
Cấu hình đề xuất: StorageV2 Standard, Hot, LRS, Central India; container private;
VM dùng Managed Identity thay storage key; backup hằng ngày 03:00 giờ Việt Nam,
giữ 14 bản hằng ngày. Đây là lịch/chính sách đề xuất, chưa được cài đặt.

Giá Retail Prices API kiểm tra ngày 27/10/2026, USD, GPv2 Hot LRS Central India:

| Thành phần | Giá niêm yết |
|---|---|
| Dung lượng bậc đầu (dưới 51.200 GB) | 0,020 USD/GB/tháng |
| Ghi | 0,055 USD/10.000 thao tác |
| Đọc | 0,0044 USD/10.000 thao tác |

Ví dụ khi giữ đủ 14 bản, mỗi bản nén 1 GB: khoảng 14 GB, riêng lưu trữ khoảng
0,28 USD/tháng. Mỗi bản 10 GB: khoảng 140 GB, 2,80 USD/tháng. Chưa gồm thao tác,
egress, thuế, các tính năng bổ sung hoặc giá riêng theo subscription. Media mới
làm thay đổi tổng dung lượng; số 56 KiB database ban đầu không dự báo mức tăng.
Soft delete/versioning nếu bật cũng cần tính vào retention và chi phí.

Nguồn: [Retail Prices API](https://prices.azure.com/api/retail/prices),
[Blob pricing](https://azure.microsoft.com/en-us/pricing/details/storage/blobs/),
[access tiers](https://learn.microsoft.com/en-us/azure/storage/blobs/access-tiers-overview).
LRS bảo vệ theo thiết kế của dịch vụ trong một khu vực, không phải dự phòng thảm
họa đa vùng. Container backup này không tự chuyển media ứng dụng sang Blob;
ứng dụng hiện vẫn dùng SQLite và filesystem trên VM.

## 4. Luồng tài khoản, đăng nhập và phân quyền hiện tại

Nguồn kiểm tra: `backend/app/auth.py`, `backend/app/main.py`,
`frontend/features/auth/AuthGate.tsx`, `frontend/app/login/page.tsx`, [AUTH.md](AUTH.md).

1. Người vận hành tạo tài khoản trước bằng CLI, chọn vai trò `user` hoặc `admin`.
   Chưa có đăng ký công khai, xác minh email hoặc đăng nhập Google/SSO.
2. Người dùng mở website; frontend kiểm tra phiên bằng `/api/auth/me`.
3. Chưa có phiên hợp lệ thì tới `/login`, giữ địa chỉ cần quay lại. Đã có phiên
   hợp lệ thì mở workspace trực tiếp.
4. Backend kiểm tra email/mật khẩu đã lưu, trạng thái tài khoản và giới hạn đăng
   nhập thất bại; tạo session và cookie HttpOnly nếu hợp lệ, không tạo user mới.
5. Backend dùng danh tính từ session để giới hạn dữ liệu/thao tác; không tin user ID
   tùy ý do trình duyệt gửi. User chỉ thấy nội dung thuộc mình; admin có quyền
   với mọi bài giảng. Quiz/job/audio/upload/portal liên quan được kiểm tra quyền.

`user` vừa có thể chỉ bản ghi tài khoản, vừa là tên vai trò thường. Bản ghi tài
khoản tồn tại trước đăng nhập; đăng nhập chứng minh danh tính rồi mới truy cập
workspace và dữ liệu theo quyền. Một SQLite dùng chung lưu dữ liệu nhiều tài khoản,
không phải mỗi tài khoản một database. Vai trò user hiện là người sử dụng công cụ
giảng viên, không đồng nghĩa sinh viên có màn hình làm bài.

Mật khẩu lưu dạng hash scrypt có salt, không lưu plaintext. Session sống tối đa
7 ngày theo code hiện tại. Logout thu hồi session, không xóa dữ liệu bài giảng.
Đổi mật khẩu/khóa tài khoản thu hồi các session của tài khoản. Admin đầu tiên
nhận dữ liệu cũ chưa có owner. Chưa có giao diện quản lý user/role hoặc tự phục
hồi mật khẩu; những thao tác này được thực hiện bằng CLI.

## 5. Dữ liệu bền vững, cache và dữ liệu tạm

| Loại | Nơi lưu hiện tại | Vòng đời hiện có |
|---|---|---|
| Tài khoản/hash mật khẩu, session, bài giảng, transcript, quiz, approval/revision, job và bản portal | SQLite, mặc định `backend/data/lectureflow.sqlite` | Tồn tại sau reload/logout/restart. Session có hạn 7 ngày; dữ liệu nghiệp vụ không có TTL tự xóa theo phiên |
| Media gốc, audio/chunk/playback phục vụ xử lý | Filesystem dưới DATA_DIR, thường `backend/data/media` | Không có chính sách tự xóa tổng quát đã triển khai cho nội dung hoàn thành |
| Checkpoint/cache STT và nhóm quiz | Bảng `ai_cache` trong SQLite | Tái sử dụng kết quả khi retry/khớp khóa nội dung-cấu hình; chưa có TTL/dọn định kỳ chung |
| Upload đang dở | Các phần dưới `DATA_DIR/uploads`, metadata trong SQLite | Phiên chưa hoàn tất hết hạn sau 7 ngày; hết hạn không tự dọn file. Có CLI offline `app.upload_cleanup`, preview mặc định, `--apply` mới xóa phần đủ điều kiện |
| Bản ghi capture phục hồi | IndexedDB trên thiết bị/trình duyệt, gắn origin/profile và tài khoản | Không tự xóa khi logout/upload; có thao tác xóa. Xóa site data, mất thiết bị hoặc browser eviction có thể mất; không đồng bộ cloud |
| Nháp chưa lưu trên màn hình | State của frontend, có guard và khả năng tải nháp JSON | Chưa phải dữ liệu server nếu chưa lưu thành công; không coi mọi nháp là được giữ sau reload |
| Journal hệ thống | Journald trên VM | Retention riêng, không quyết định vòng đời dữ liệu bài giảng hoặc backup |
| Archive backup | Thư mục backup trên VM | Độc lập dữ liệu live; hiện chưa có lịch/retention tự động hoặc bản Blob |

Cache cũng được lưu trên đĩa; từ "cache" không có nghĩa tự hết hạn hoặc bị xóa khi
đóng website. Dữ liệu bền vững cũng không có nghĩa được bảo đảm giữ vĩnh viễn:
mất ổ đĩa/VM hoặc thao tác xóa có thể gây mất dữ liệu nếu không có backup.

Audio được gửi Groq để STT và transcript được gửi Gemini để sinh quiz trong luồng
AI thật. Chính sách lưu dữ liệu của provider là phần khác với lưu trên VM;
chưa đánh giá hoặc cam kết retention phía provider trong tài liệu này.

## 6. Các quyết định cần trao đổi với giảng viên

- Ai được cấp tài khoản, ai tạo/khóa tài khoản, có cần tự đăng ký/SSO không?
- Một giảng viên chỉ sở hữu nội dung cá nhân hay cần chia sẻ theo lớp/nhóm?
  Hiện chưa có thực thể lớp/khóa học và cơ chế chia sẻ tương ứng.
- Giữ media gốc bao lâu sau khi có transcript? Giữ transcript/quiz bao lâu?
  Khi xóa bài có cần xóa media, cache, portal và dữ liệu trong backup không?
- Có cần quota dung lượng/số bài theo user? Giới hạn 250 MB mỗi file hiện tại
  không phải quota tổng tài khoản.
- Có cho phép gửi bài giảng tới Groq/Gemini, cần đồng ý/ẩn thông tin nào?
- Chấp nhận mất tối đa bao nhiêu dữ liệu và mất bao lâu để phục hồi (RPO/RTO)?
  Backup ngày chỉ cho RPO mục tiêu khoảng 24 giờ khi lịch/upload thành công,
  không phải cam kết hiện tại. RTO chưa đo bằng diễn tập toàn ứng dụng.
- Có duyệt Blob Storage/retention 14 ngày và ngân sách không? Chi phí giám sát
  Azure, nếu dùng, cũng cần xem riêng. Chưa tạo tài nguyên trả phí mới.

## 7. Điểm tiếp tục

Chờ người dùng trao đổi giảng viên và quyết định phạm vi/chi phí. Khi tiếp tục,
đọc lại CURRENT_STATE/AZURE_RUNBOOK, xác minh thực trạng VM rồi làm backup timer,
upload Blob với quyền tối thiểu, restore riêng từ Blob, monitoring/alert và
update/rollback theo từng bước. Không mặc định các đề xuất trong đây đã triển khai.
