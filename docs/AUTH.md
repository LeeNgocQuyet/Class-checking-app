# Tài khoản và quyền truy cập nội bộ

LectureFlow hiện có hai mức quyền: `user` và `admin`. Không có bảng khóa học,
đăng ký công khai, SSO, danh sách sinh viên hoặc phân quyền theo lớp. Trường
`course` trên bài giảng vẫn là văn bản mô tả.

## Tạo và quản lý tài khoản

Sau khi cài dependency, chạy từ thư mục `backend`:

```bash
../.venv/bin/python -m app.auth create-user --email admin@example.com --role admin
../.venv/bin/python -m app.auth create-user --email lecturer@example.com --role user
```

Trên Windows thay `../.venv/bin/python` bằng `..\.venv\Scripts\python.exe`.
Mật khẩu được nhập kín, tối thiểu 12 ký tự. Không truyền mật khẩu trong tham số
lệnh hoặc lưu vào `.env`.

```bash
../.venv/bin/python -m app.auth set-password --email lecturer@example.com
../.venv/bin/python -m app.auth disable-user --email lecturer@example.com
```

Đặt lại mật khẩu hoặc khóa tài khoản thu hồi mọi phiên của tài khoản đó. Không
thể khóa admin cuối cùng. Admin đầu tiên nhận quyền sở hữu các bài giảng và
phiên upload cũ chưa có `owner_id`; không xóa hoặc di chuyển media.

## Quyền và phiên

- `user` chỉ thấy và thao tác với bài giảng mình tạo, cùng quiz, job, media,
  upload session và bản portal liên quan. Vẫn tự duyệt quiz theo workflow hiện có.
- `admin` có cùng thao tác trên mọi bài giảng. Việc tạo/khóa tài khoản được thực
  hiện tại máy chủ bằng lệnh ở trên, chưa có giao diện quản trị.
- Các ID không thuộc quyền truy cập trả 404; chưa đăng nhập trả 401. Các thao
  tác ghi thiếu CSRF token trả 403.
- Phiên dùng cookie `HttpOnly`, `SameSite=Lax`, hết hạn sau 7 ngày. Với HTTPS,
  đặt `SESSION_COOKIE_SECURE=true` trong `backend/.env` rồi khởi động lại API.
- Endpoint portal nhận bản xuất bản dùng `PORTAL_TOKEN` riêng giữa worker và API.
  Hãy thay giá trị mặc định nếu chạy ngoài máy local. Endpoint đọc portal yêu cầu
  đăng nhập và áp dụng quyền sở hữu.

Bản ghi trình duyệt mới được gắn với tài khoản. Bản ghi IndexedDB từ trước khi
có đăng nhập chỉ hiện với admin trên cùng profile trình duyệt; việc đăng xuất
không tự xóa chúng. Dữ liệu trong cùng browser profile không phải ranh giới bảo
mật giữa những người cùng dùng hệ điều hành; mỗi người nên dùng profile riêng.

Đăng nhập và phân quyền là bước bảo vệ dữ liệu nội bộ, chưa bao gồm các yêu cầu
để triển khai production như SSO, reset mật khẩu tự phục vụ, HTTPS/deployment,
audit log hay chính sách lưu giữ dữ liệu.
