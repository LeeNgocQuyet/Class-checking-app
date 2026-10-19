# Rà soát UI LectureFlow — 19/10/2026

Trạng thái: đã triển khai phần frontend trên nhánh `codex/ui-cleanup`, chờ người
dùng review. Main có auth (`0db9b26`) đã được tích hợp bằng merge `d127be7`, giữ
các chỉnh sửa/tài liệu trước đó. Bảng phát hiện bên dưới giữ làm checklist gốc.
Chưa triển khai bản UI này lên Azure và chưa nghiệm thu trực tiếp bản render
desktop/mobile bằng trình duyệt trong phiên.

## Phần đã cập nhật

- Khung chung cho Tổng quan, Bài giảng, Kiểm duyệt, Bài đã xuất bản và Bản ghi
  trên thiết bị; dùng tài khoản thật, vai trò và đăng xuất của main.
- Bỏ banner audio có số liệu cố định và đường tạo bài mẫu khỏi luồng chính.
  Giữ nhãn phân biệt nếu dữ liệu mẫu cũ vẫn tồn tại.
- Tìm kiếm tên/môn, lọc trạng thái/khoảng ngày, sắp xếp, phân trang; URL giữ tab,
  bài giảng, màn chi tiết và bộ lọc; hỗ trợ Back/Forward.
- Tách Bản chép lời/Bộ câu hỏi; hiển thị riêng trạng thái bài và quiz.
- Giữ dữ liệu khi refresh lỗi, báo mất kết nối và cho thử lại. Không hiển thị
  trạng thái key cấu hình thành kết nối AI thành công.
- Dialog native quản lý focus; ESC/đóng bị khóa lúc thu/upload. Kiểm tra tên,
  progress bar theo byte thật, lối riêng cho bản ghi phục hồi, cảnh báo địa chỉ
  chưa đáp ứng thu âm an toàn. Giới hạn capture/upload không đổi.
- Bảo vệ bản chưa lưu khi điều hướng/reload, giữ bản nháp khi revision trên
  server thay đổi, tải nháp JSON và chọn dùng phiên bản mới có xác nhận.
- Validation tại câu hỏi, thu gọn/mở/đi tới câu, tiến trình duyệt/xuất bản; câu
  mới chưa được tự chọn đáp án/nguồn. Backend vẫn quyết định tính hợp lệ.
- Kho đã xuất bản dùng cùng shell, tìm kiếm/phân trang, chi tiết ID thu gọn,
  phân biệt tải lỗi với chưa có bài; giữ mô tả chính xác kênh mock hiện tại.
- Login có hiện/ẩn mật khẩu, hướng dẫn tài khoản, thử lại phiên và trở về URL
  cùng origin sau đăng nhập; cải thiện cỡ chữ, responsive và keyboard tab chi tiết.

## Kiểm chứng và cách review

- 76 backend tests và 50 frontend tests đạt; production build/TypeScript đạt.
  Xem [VALIDATION.md](VALIDATION.md).
- Các tiến trình Windows khởi động từ giai đoạn 2 cũ chưa tự cập nhật theo Git.
  Tại lần kiểm tra, `/api/auth/me` và `/login` của chúng vẫn trả 404. Không dùng
  cửa sổ cũ đó để kết luận UI mới chưa có auth.
- Bản có auth cần API, worker và frontend chạy cùng revision và frontend được
  build/restart. Nếu database chưa có tài khoản, xem [AUTH.md](AUTH.md) để tạo
  bằng CLI; không tạo tài khoản mặc định hoặc tắt auth để review.
- Trên Azure, đối chiếu revision và unit theo [AZURE_RUNBOOK.md](AZURE_RUNBOOK.md)
  trước khi cập nhật. Chưa có thao tác push/deploy của đợt sửa UI này.
- Review cả màn hình trống/lỗi/dữ liệu thật, bộ lọc và reload, sửa chưa lưu rồi
  Back/sidebar, xung đột revision, pause/resume, mobile và keyboard.

Các tính năng cần backend ở phần Phân chia phạm vi bên dưới chưa được thêm nút
giả hoặc triển khai trong đợt này; domain/HTTPS và tích hợp trường thật vẫn riêng.

## Nguyên tắc

- Giao diện phục vụ giảng viên làm việc với nội dung thật; thuật ngữ nhất quán.
- Không hiển thị kết quả giả, trạng thái dịch vụ xanh hoặc tích hợp trường thật
  khi chưa có bằng chứng. Bỏ nội dung demo khỏi luồng chính không đồng nghĩa
  phải xóa fixture kiểm thử hoặc bỏ nhãn dữ liệu mẫu cũ.
- Localhost là địa chỉ nội bộ hợp lệ giữa các tiến trình trên Azure; không thay
  hàng loạt `127.0.0.1` chỉ để đổi cảm giác sản phẩm. Domain/HTTPS là việc vận hành.
- Giữ auth/phân quyền và các quy tắc approve/revision/source/publish ở backend.

## Phát hiện và đề xuất

| Mức | Khu vực / căn cứ | Hiện trạng | Đề xuất |
|---|---|---|---|
| P0 | Nền phiên bản | Nhánh UI chưa có các commit auth của main | Trước triển khai UI tiếp, bảo toàn thay đổi và thống nhất tích hợp với main; không sửa trên nền cũ rồi bỏ mất login/phân quyền |
| P1 | Nội dung, `content/vi.ts` | Đã dọn nhãn demo và nút bài mẫu, nhưng thông báo vẫn nhắc localhost/backend/API/worker; quiz/transcript/buổi học/bài giảng dùng lẫn | Dùng Bài giảng, Bản chép lời, Bộ câu hỏi, Bài kiểm tra đã xuất bản; lỗi nói tác động và thao tác giảng viên có thể làm; chi tiết kỹ thuật nằm trong trợ giúp/vận hành |
| P1 | Tổng quan, `WorkspaceView.tsx` | Hero quảng bá lớn; waveform và thời lượng 04:32 cố định là trang trí; thống kê nhỏ nằm phía dưới | Giữ phong cách hiện tại nhưng giảm hero, bỏ thẻ audio giả, ưu tiên việc cần làm, bài gần đây, thống kê từ dữ liệu thật và hai hành động Thu/Tải lên |
| P1 | Trạng thái hệ thống | Chấm xanh ở topbar là tĩnh; health chỉ cho biết đã cấu hình key; lỗi refresh định kỳ bị bỏ qua | Không dùng chấm xanh tĩnh để gợi ý sẵn sàng; thể hiện đang tải, mất kết nối, dữ liệu cũ và nút thử lại; không gọi có key là đã kết nối AI thành công |
| P1 | Điều hướng, `useWorkspaceViewModel.ts` | Tab/bài đang mở chỉ lưu trong React state; reload mất vị trí, Back của browser không phản ánh điều hướng | Có URL cho danh sách/chi tiết/kiểm duyệt; reload/Back/Forward đúng nơi; giữ bộ lọc nếu bổ sung |
| P1 | Chỉnh sửa, `useReviewViewModel.ts` | Nút Back có confirm nhưng sidebar/brand/reload không dùng cùng guard; revision mới thay state chỉnh sửa | Bảo vệ mọi đường rời trang khi dirty, báo xung đột phiên bản và cho phục hồi/copy nội dung đang sửa; không ghi đè nháp âm thầm |
| P1 | Upload, `WorkspaceView.tsx` | Tiến độ dạng text; nhiều hướng dẫn và danh sách bản cục bộ dồn chung modal; không có form bắt buộc tên bài | Xác thực tên trước gửi, chia thông tin rõ ràng; progress bar từ byte/phần thật; pause/resume và hoàn tất rõ; không đổi pause thành hủy/xóa |
| P1 | Thu Meet, `CaptureView.tsx` | Có timer và trạng thái lưu nhưng chưa có kiểm tra secure context riêng trước thu | Hiện điều kiện trình duyệt/kết nối phù hợp trước khi xin quyền; phân biệt chọn nguồn/đang thu/đang lưu/đang tải; hướng dẫn audio tab; giữ giới hạn 10 phút |
| P1 | Bài giảng/quiz, `WorkspaceView.tsx` | Có activeQuiz thì mở Review trực tiếp; trạng thái hàng gộp quiz và bài giảng thành một badge | Cho chuyển rõ giữa Bản chép lời và Bộ câu hỏi; hiển thị riêng trạng thái xử lý bài và trạng thái duyệt/xuất bản |
| P1 | Kiểm duyệt, `ReviewView.tsx` | Mọi câu đều mở toàn bộ; toolbar ở đầu; lỗi validation thường chung, add mặc định có đáp án và nguồn đầu | Cho thu gọn/đi tới câu, chỉ rõ ô lỗi, toolbar dễ tiếp cận và số thay đổi chưa lưu; câu mới cần người dùng xác nhận đáp án/nguồn thay vì mặc định coi là đã kiểm tra |
| P1 | Luồng publish | Các trạng thái hợp lệ đã được backend bảo vệ; UI cần diễn giải rõ và xử lý lỗi | Thể hiện Nháp → Đang duyệt → Đã duyệt → Đã xuất bản; phân biệt đã lưu/đã duyệt/đã gửi thành công; retry không tạo trùng; nêu ý nghĩa khóa sửa sau xuất bản |
| P1 | Portal, `PortalView.tsx` | Trang riêng dạng card, mở tab mới, hiển thị ID thô và có đáp án; backend vẫn mock gateway | Tổ chức như kho bài đã xuất bản dành cho giảng viên trong cùng shell; đưa mã kỹ thuật vào chi tiết; giữ mô tả chính xác kênh hiện tại chưa tích hợp trường |
| P1 | Empty/error | Portal có thể hiện lỗi tải cùng empty state như chưa có bài; review trống đã có thông điệp riêng | Phân biệt chưa có dữ liệu, không có kết quả lọc, đang tải và tải thất bại; mỗi trạng thái có hành động phù hợp |
| P2 | Danh sách | Chưa có tìm kiếm, lọc, sắp xếp/phân trang; số cần duyệt không tính APPROVED nhưng tab review có chứa APPROVED | Bổ sung tìm kiếm tên/môn, lọc trạng thái và ngày; thống nhất badge/count với ý nghĩa Đang chờ duyệt và Chờ xuất bản |
| P2 | Bản ghi cục bộ | Có khôi phục/xóa hai bước; danh sách nằm trong modal thêm bài | Cho lối truy cập riêng, hiển thị ngày/dung lượng/trạng thái, giữ nhãn thiết bị/trình duyệt; không làm người dùng tưởng đã đồng bộ cloud |
| P2 | Đăng nhập/tài khoản trên main | Login đã có nhưng cơ bản; một số text hard-code, chưa có hiện/ẩn mật khẩu; AuthGate báo lỗi yêu cầu reload | Đồng bộ nhận diện/text, hiện/ẩn mật khẩu, lỗi tại form, nút thử lại kiểm tra phiên; giữ email/role/logout thật. Không thêm đăng ký/quên mật khẩu nếu backend chưa hỗ trợ |
| P2 | Mobile/accessibility | CSS dùng nhiều cỡ 8–12px; modal có aria-dialog nhưng chưa quản lý focus/ESC/inert; CSS main đã hiện lại profile mobile | Nâng cỡ chữ/nút, kiểm tra tương phản, focus trap/return và keyboard; ESC tuân thủ trạng thái đang thu/upload; test breakpoint và tài khoản mobile |

## Phân chia phạm vi

### Có thể thực hiện chủ yếu ở frontend

- Nội dung, bố cục, URL navigation, tìm kiếm/lọc trên dữ liệu đã tải.
- Progress bar từ dữ liệu có sẵn, guards, trạng thái tải/lỗi, form validation.
- Thành phần dùng chung: button, field, status badge, dialog, toast, empty state.
- Login polish trên auth main hiện có, không thay đổi cơ chế quyền.

### Cần backend hoặc xác nhận sản phẩm riêng

- Đổi tên môn học không tạo ra thực thể khóa học/lớp; hiện `course` chỉ là nhãn.
- Sửa metadata/xóa/lưu trữ bài giảng, sinh lại nhiều bộ câu hỏi, chọn số câu/độ
  khó cho từng lần sinh: chưa có đủ endpoint theo yêu cầu đó; không thêm nút giả.
- Sửa transcript, lịch sử phiên bản đầy đủ hoặc đồng bộ đóng quiz sang portal
  cần nghiệp vụ/backend; không chỉ chỉnh view.
- Portal trường thật, sinh viên làm bài/chấm điểm vẫn ngoài luồng UI hiện có.
- HTTPS/domain trên Azure thực hiện với Caddy/systemd đang có, không cần mặc định
  chuyển sang Docker. Không coi đổi chữ localhost là hoàn tất vận hành public.

## Thứ tự đề xuất để review

1. Thống nhất nền main có auth và quy ước tên/trạng thái.
2. App shell + Tổng quan + Bài giảng + đăng nhập/tài khoản.
3. Thêm bài giảng/thu/upload, tiến độ và khôi phục.
4. Bản chép lời, biên soạn/kiểm duyệt, bảo vệ thay đổi và xuất bản.
5. Kho đã xuất bản, mobile/accessibility, nghiệm thu desktop/mobile trên Azure.

Mỗi đợt cần trạng thái thường, trống, đang tải, thất bại và phục hồi. Nghiệm thu
UI không thay thế nghiệm thu AI, auth hay vận hành Azure.
