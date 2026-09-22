# M5 — Bộ đệm bản ghi Meet trên trình duyệt

M5 bổ sung lưu các đoạn MediaRecorder vào IndexedDB. Không đổi API/backend,
không thêm dịch vụ cloud hoặc dependency chạy thật. `fake-indexeddb` chỉ là
dev dependency để kiểm thử transaction, không tạo audio giả trong ứng dụng.

## Sử dụng

1. Mở Thu từ Google Meet, nhập tiêu đề/môn học và chọn nguồn âm thanh như trước.
2. Trong lúc thu, giao diện hiển thị số byte đã commit vào bộ nhớ cục bộ. Mỗi
   sự kiện dataavailable được đưa vào hàng ghi tuần tự.
3. Dừng bình thường: đợi những đoạn cuối commit, đánh dấu READY, rồi gửi đúng file
   đó qua M4. Server nhận thành công chỉ đánh dấu bản cục bộ, không xóa audio.
4. Sau reload/đóng mở trình duyệt, trang chính báo có bản ghi lưu cục bộ. Mở mục
   bản ghi, chọn khôi phục và gửi lên hoặc chuẩn bị link tải bản dự phòng.
5. Nếu bản đang được tab khác sử dụng, thao tác khôi phục/xóa bị từ chối. Dừng
   tab thu trước khi thử lại. Không dùng timeout để chiếm bản ghi của tab đang sống.
6. Xóa bản cục bộ cần hai bước: chọn xóa rồi xác nhận. Việc này không xóa bài giảng
   hoặc media đã nhận trên server.

Bản bị ngắt có cảnh báo riêng. Khôi phục sẽ dùng phần đã lưu; không tự bật lại mic,
xin lại quyền chia sẻ, nối một phiên MediaRecorder khác vào bản cũ hoặc tự upload
ngay khi mở trang. Người dùng phải chọn gửi phần đã lưu. Nên tải về nghe kiểm tra
trước, vì file sau crash có thể thiếu đoạn cuối hoặc không phát được.

Nếu IndexedDB không mở được thì không bắt đầu thu. Nếu ghi lỗi/hết quota trong
lúc thu, dừng recorder và giữ bản RAM để tải về trong trang hiện tại. Không tự
gửi bản cục bộ thiếu đoạn. Hãy tải bản RAM trước khi đóng trang hoặc bắt đầu bản
thu mới. Các đoạn đã commit vẫn có thể khôi phục sau đó; đoạn chưa ghi không được
đánh dấu đã lưu. Lỗi MediaRecorder cũng đánh dấu bản bị ngắt.

## Kiến trúc và dữ liệu

- `frontend/models/recordings.ts`: IndexedDB, xác minh thứ tự, dựng File và Web Locks.
- `features/lecture/useCaptureViewModel.ts`: lifecycle nguồn âm thanh, hàng ghi,
  chờ final chunk, xử lý lỗi và bản RAM dự phòng.
- `features/lecture/useSavedRecordingsViewModel.ts` + `SavedRecordingsView.tsx`:
  danh sách, khôi phục, download và xóa có xác nhận.
- Workspace giữ metadata gốc khi retry/upload và đánh dấu server đã nhận.

Database `lectureflow-recordings-v1`, version 1:

| Store | Nội dung |
|---|---|
| recordings | UUID, title, course, filename, mime, timestamps, state, bytes, chunkCount, uploadedLectureId |
| chunks | Khóa [recordingId, index], Blob; index phụ recordingId để xóa theo bản ghi |

Mỗi chunk và bộ đếm metadata được ghi cùng readwrite transaction với durability
strict. Chỉ cập nhật số byte đã lưu sau transaction complete. Chunk phải liên tục
từ index 0; không tiếp tục append sau một chunk lỗi. Read kiểm tra index, số phần
và tổng byte trước khi tạo file. Delete metadata/chunks cũng cùng transaction.

Web Lock theo UUID được giữ suốt capture và quá trình lưu cuối. Khôi phục/upload
từ danh sách hoặc xóa cũng lấy lock đó; tab chết sẽ giải phóng lock. Không có
fallback chỉ khóa trong RAM nếu browser thiếu Web Locks, vì không bảo vệ được
hai tab. IndexedDB/Web Locks hoạt động theo origin; dùng Chrome trên localhost
hoặc HTTPS.

Tên file, tiêu đề, môn học và source=meeting giữ nguyên qua lần khôi phục, nên
manifest/checksum M4 nhận lại phiên upload cũ nếu byte giống nhau. M4 vẫn xử lý
trường hợp server đã nhận nhưng mất response. Bản bị cắt ngắn có byte khác sẽ là
phiên upload khác; không coi nó là bản hoàn chỉnh đã gửi trước đó.

Giới hạn hiện tại vẫn là khoảng 10 phút mỗi lần thu, tối đa 250 MiB hoặc giới hạn
upload nhỏ hơn từ server. Timer tính thời gian đã trôi qua thay vì đếm số chunk.
RAM fallback giữ audio trong phiên thu nên M5 chưa loại bỏ hoàn toàn chi phí RAM.
Không tự xóa bản cũ và không có retention theo ngày trên browser; cần chủ động
tải bản dự phòng và dọn bản không dùng để tránh hết quota.

## Giới hạn cần hiểu đúng

- Không bảo đảm zero-loss khi crash: MediaRecorder chưa phát ra Blob hoặc
  transaction chưa commit thì không thể khôi phục. `timeslice=1000` không cam
  kết mỗi giây có một đoạn, đặc biệt khi trình duyệt bị treo/suspend. Xem
  [MediaRecorder dataavailable](https://developer.mozilla.org/en-US/docs/Web/API/MediaRecorder/dataavailable_event).
- Ứng dụng gọi `navigator.storage.persist()` nhưng browser có thể từ chối; khi
  đó hiển thị cảnh báo. Persistent storage cũng không ngăn người dùng xóa site
  data. Xem [StorageManager.persist](https://developer.mozilla.org/en-US/docs/Web/API/StorageManager/persist).
- Không bảo đảm transaction cuối chạy xong khi đóng tab; beforeunload/pagehide
  chỉ là hỗ trợ lifecycle, không phải cơ chế lưu bắt buộc khi thoát.
- Khóa giữa các tab dùng [Web Locks](https://developer.mozilla.org/en-US/docs/Web/API/Web_Locks_API).
  Không cần heartbeat cục bộ hoặc suy đoán một tab đã chết sau vài giây.
- Đổi localhost sang 127.0.0.1, đổi port hoặc domain tạo origin khác. Browser
  profile khác, private browsing, thiết bị/OS khác không tự chia sẻ bản ghi.
- **Dual boot Windows → Ubuntu không chuyển IndexedDB.** Trước khi đổi OS/profile,
  tải các bản cần giữ thành file và sao chép riêng. Không commit media vào Git.
  Upload file dự phòng qua chế độ upload có source khác meeting nên là phiên M4
  mới; tiếp tục trực tiếp từ kho cục bộ cùng origin mới giữ source/metadata gốc.

## Checkpoint nghiệm thu

| Checkpoint | Kiểm chứng |
|---|---|
| CP5.1 — IndexedDB | Thứ tự byte/file identity, transaction rollback, phát hiện thiếu chunk |
| CP5.2 — Capture | Chờ final write trước upload; lỗi quota dừng thu; giữ RAM fallback; pagehide/unmount không auto-upload |
| CP5.3 — Recovery | Remount giữ metadata, upload lỗi không xóa dữ liệu, thành công vẫn giữ audio, lock ngăn tab khác sửa/xóa |
| CP5.4 — Vận hành | Xóa có xác nhận, thông báo scope origin/quota, hướng dẫn chuyển Ubuntu |

Unit/integration tests dùng fake-indexeddb và MediaRecorder fixture có nhãn trong
test; chúng không chứng minh Chrome thực tế, âm thanh Meet hoặc WebM sau crash.
Không có test nào gửi audio người dùng tới AI ngoài.

Kết quả trong phiên Windows: 38 frontend tests đạt; Next.js production build
và TypeScript đạt. Backend không thay đổi trong M5.

Nghiệm thu thủ công trên Chrome/Ubuntu:

1. Thu 20–30 giây, dừng, tải bản cục bộ và nghe; đối chiếu bản backend nhận.
2. Thu rồi reload/đóng tab, mở lại cùng origin; tải phần đã lưu, nghe và gửi lại.
3. Mở hai tab: đang thu ở A thì B không được khôi phục/xóa cùng bản; đóng A rồi B
   khôi phục được phần đã commit.
4. Tắt backend/mạng sau khi dừng thu: bản vẫn ở danh sách; bật lại và khôi phục
   không cần chọn file, giữ tiêu đề/môn học cũ, chỉ một bài giảng khi complete retry.
5. Mô phỏng quota/storage bị chặn, xác minh dừng thu và link RAM fallback.
6. Xóa có xác nhận chỉ xóa bản đã chọn; bản khác và media trên server còn nguyên.

Chrome/Ubuntu, quyền chia sẻ tab audio và việc phát WebM sau crash vẫn cần kiểm
tra thực tế; M3/cloud chưa được triển khai trong milestone này.
