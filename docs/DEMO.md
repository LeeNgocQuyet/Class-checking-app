# Kịch bản demo chiều 14/09/2026

## Trước demo
- Tạo tài khoản admin theo README và đăng nhập trước khi mở bài mẫu hoặc portal.
- Từ M2, cần chạy cả API và worker; `start-demo.ps1` chạy cả hai. Xem [DURABLE_WORKER.md](DURABLE_WORKER.md).
- Nhập API key trong backend/.env, khởi động lại. Kiểm tra trạng thái kết nối chỉ cho biết có key, chưa xác nhận key hợp lệ.
- Dùng video 5–10 phút tiếng Việt xen thuật ngữ Anh. Chạy thật một lần, kiểm tra transcript và ít nhất 5 câu hỏi.
- Mở Chrome, thu thử 15–30 giây âm thanh tab và microphone. Nếu không thu được, dùng upload.
- Chuẩn bị sẵn một quiz từ video thật; không phụ thuộc việc nhà cung cấp còn quota ngay lúc trình bày.
- Bài minh họa cố định là phương án kiểm tra workflow, phải giải thích rõ khi sử dụng.

## Trình diễn 5 phút
1. Tổng quan: hỗ trợ giảng viên, không thay quyết định chuyên môn.
2. Thu Meet hoặc upload; xem các bước xử lý và transcript timestamp.
3. Sinh quiz, bấm nguồn để đối chiếu nội dung; sửa một lựa chọn và lưu.
4. Phê duyệt, gửi sang portal, mở portal thấy quiz vừa nhận.
5. Giải thích interface, nguồn tham chiếu, kiểm tra revision và retry idempotent.

## Cần hỏi giảng viên
- API và quyền truy cập portal thực tế; format import nếu không có API.
- Có bắt buộc near-real-time không, hay xử lý sau buổi đủ cho phạm vi khóa luận?
- Tạo quiz định kỳ theo tuần/buổi/topic; có cần gom nhiều buổi?
- Bộ tiêu chí đánh giá: chính xác, bám nội dung, nguồn hỗ trợ đáp án, tỷ lệ sửa và thời gian kiểm duyệt.
