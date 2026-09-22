# M4 — Upload tiếp tục sau gián đoạn

Cập nhật M5: bản thu Meet đã có kho IndexedDB để khôi phục với metadata gốc;
xem [RECORDING_BUFFER.md](RECORDING_BUFFER.md).

M4 chạy được local, không phụ thuộc M3/cloud. Giữ một API, một worker và SQLite
trên cùng ổ đĩa local. Không thêm Redis, dịch vụ ngoài hoặc dependency mới.

## Cách sử dụng

Chọn file và nhập tiêu đề/môn học, rồi tải lên như trước. Giao diện hiện tiến độ
số phần đã nhận và nút tạm dừng. Mỗi request được thử tối đa 3 lần với timeout
30 giây/lần; lỗi nghiệp vụ như checksum sai không tự retry. Khi hết retry,
giữ file trong trang và bấm tải lại sau khi mạng phục hồi.

Sau reload hoặc mở lại trình duyệt: chọn đúng file, giữ cùng tiêu đề, môn học và
chế độ upload/meeting. Client tính SHA-256 từng phần và tìm lại phiên bằng manifest
nội dung, chỉ gửi phần server chưa có. Chỉ đọc tối đa một phần 1 MiB vào bộ nhớ để
hash; không đọc cả file lớn một lần. Tên file/thời gian sửa không được dùng thay
cho checksum. Thay nội dung/metadata tạo phiên khác. Cùng file và metadata đã
hoàn tất trả lại bài giảng cũ; muốn tạo bài khác phải đổi tiêu đề hoặc môn học.

Phiên chưa hoàn tất hết hạn sau 7 ngày tính từ lúc tạo. Client gặp HTTP 410 tạo
key mới và tải lại từ đầu. localStorage chỉ giữ ánh xạ hash → idempotency key,
không lưu media hay secret. Key mặc định được suy ra từ manifest nên vẫn tiếp tục
được nếu storage không khả dụng; key thay thế sau hết hạn chỉ bền qua reload khi
storage khả dụng. Việc chuyển browser/máy không chuyển key thay thế này.

Bản ghi Meet được M5 lưu từng phần vào IndexedDB. Khôi phục từ danh sách cục bộ
giữ source/metadata gốc để tiếp tục M4. Nếu upload file dự phòng bằng chế độ khác
thì đó là phiên mới. Audio chưa được MediaRecorder phát ra hoặc chưa commit vào
IndexedDB vẫn có thể mất khi trình duyệt đóng; nên tải bản dự phòng khi cần giữ lâu dài.

## API và tính nhất quán

| Endpoint | Hợp đồng |
|---|---|
| POST `/api/uploads` | Header Idempotency-Key bắt buộc; manifest gồm title, course, source, suffix, size, hashes; trả 201 và phiên hiện tại |
| GET `/api/uploads/{id}` | Trả chunk_size, received, status, expires_at; kiểm tra lại hash các phần đã lưu |
| PUT `/api/uploads/{id}/chunks/{index}` | Body nhị phân tối đa 1 MiB, xác minh đúng độ dài và SHA-256 trước khi ghi |
| POST `/api/uploads/{id}/complete` | Kiểm tra đủ phần, ráp file, tạo lecture + job + trạng thái COMPLETED nguyên tử; trả 202 |

Giới hạn tổng theo UPLOAD_MAX_MB, tối đa 250 MiB; phần cuối có thể ngắn hơn.
Source chỉ nhận upload/meeting; suffix chỉ nhận mp3/mp4/webm/wav/m4a. File có
đuôi hợp lệ chưa chứng minh media hợp lệ: FFmpeg/STT kiểm tra nội dung thật khi
worker xử lý, tuyệt đối không fallback sang fixture.

Session dùng records kind=upload và request_receipts sẵn có; không tạo lecture
UPLOADING cho các phiên mới. Chunks nằm tại DATA_DIR/uploads/{session UUID}/{index}.
Ghi file tạm, flush/fsync rồi tạo hard link nguyên tử tới tên phần; filesystem
local phải hỗ trợ hard link (ví dụ NTFS/ext4). Phần đúng checksum đã tồn tại không
bị thay thế khi gửi trùng. Server chỉ xác nhận sau khi ghi xong. Request
bị ngắt giữa chừng không xác nhận phần đó; client gửi lại toàn phần 1 MiB.
Gửi trùng cùng index chỉ chấp nhận đúng nội dung đã khai báo trong manifest.

Ráp/hash file ngoài write transaction. Trong transaction ngắn: kiểm tra trạng thái
phiên lần nữa, rename file hoàn chỉnh rồi commit lecture, job và session cùng nhau.
Nếu process dừng giữa rename và commit, retry ráp lại an toàn từ chunks. Nếu
response hoàn tất bị mất hoặc hai client hoàn tất cùng lúc, cả hai nhận cùng
lecture/job. Worker chỉ thấy job sau commit và tiếp tục dùng cơ chế M2.
Đây là phục hồi lỗi request/process; không phải cam kết chống hỏng ổ đĩa hay mất
điện ở mọi filesystem. Backup/restore bền vững thuộc M3.

Endpoint multipart cũ `/api/lectures/upload` vẫn tồn tại để tương thích; nó không
có resume/idempotency. Frontend đã chuyển hoàn toàn sang giao thức mới.

## Dọn dữ liệu tạm

Chunks được giữ sau complete để tránh xóa giữa các request đang chạy. Cần dự trù
chỗ cho chunks + original + dữ liệu FFmpeg. Công cụ sau mặc định chỉ liệt kê;
**dừng API và worker trước khi dùng --apply** để tránh tranh chấp với upload.

Từ thư mục backend, với Python của venv:

```bash
python -m app.upload_cleanup
python -m app.upload_cleanup --apply
```

Công cụ chỉ dọn thư mục chunks của phiên COMPLETED hoặc đã hết hạn, giữ receipt
để retry completion không tạo trùng. Không xóa bản gốc của bài giảng. Không có
scheduler dọn tự động. File ráp mồ côi trong media sau crash trước commit có thể
được lần complete kế tiếp ghi lại; nếu phiên hết hạn và không thử lại, cần xem xét
dọn thủ công sau backup. Chưa có tổng quota đĩa theo người dùng vì chưa có auth.

## Checkpoint và kiểm chứng

- CP4.1: manifest, checksum, giới hạn, ghi phần nguyên tử, restart nhận lại phần.
- CP4.2: complete idempotent, tranh chấp đồng thời, rollback giữa file/DB, một job.
- CP4.3: client chỉ gửi phần thiếu, retry hữu hạn, pause, tiến độ, nhận lại completion.
- CP4.4: hết hạn, dọn tạm offline, hướng dẫn vận hành và hồi quy M2.

Kiểm thử tự động có restart bằng process Python mới; mô phỏng mất response phía
client, gửi sai checksum, concurrent complete và lỗi trước commit. Không gọi AI
ngoài hoặc gửi media người dùng trong các kiểm thử này.

Kết quả trên Windows trong phiên triển khai: 70 backend tests, 23 frontend tests,
TypeScript và Next.js production build đạt. Có regression test giữ file đang mở
trong khi gửi trùng phần, để kiểm tra lỗi tranh chấp file trên Windows.

Trên Ubuntu cần nghiệm thu thêm bằng Chrome thật:

1. Upload file đủ lớn để có nhiều phần; tắt mạng/DevTools Offline giữa chừng.
2. Khôi phục mạng, bấm tải lại: Network chỉ PUT các phần thiếu, byte cuối đúng.
3. Reload trang, chọn lại cùng file và metadata: giữ cùng session, tiếp tục upload.
4. Restart API giữa upload rồi tiếp tục; complete hai lần vẫn một lecture/job.
5. Tạm dừng khi hoàn tất đang gửi: server có thể đã enqueue; chọn lại file trả bài cũ.
6. Thu Meet và kiểm tra audio, tải bản dự phòng; xác minh FFmpeg/STT với key/quota thật.

Chưa xác minh Chrome/Ubuntu, chất lượng AI hoặc triển khai cloud trong phiên Windows này.
