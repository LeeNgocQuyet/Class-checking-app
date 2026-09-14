# Frontend MVVM

Frontend được tổ chức theo chức năng và tách ba vai trò: Model, View, ViewModel.

```text
frontend/
├── app/                        Route Next.js và khung trang
│   ├── page.tsx                Ghép WorkspaceScreen tại /
│   ├── portal/page.tsx         Ghép PortalScreen tại /portal
│   ├── layout.tsx              Khung HTML, metadata, CSS chung
│   └── globals.css             Kiểu dáng
├── features/
│   ├── workspace/
│   │   ├── WorkspaceScreen.tsx Nối hook với View
│   │   ├── WorkspaceView.tsx   Giao diện trang chính và modal upload
│   │   └── useWorkspaceViewModel.ts
│   ├── lecture/
│   │   ├── Capture.tsx         Nối hook với View
│   │   ├── CaptureView.tsx     Giao diện thu âm
│   │   └── useCaptureViewModel.ts
│   ├── quiz/
│   │   ├── Review.tsx          Nối hook với View
│   │   ├── ReviewView.tsx      Giao diện kiểm duyệt
│   │   └── useReviewViewModel.ts
│   └── portal/
│       ├── PortalScreen.tsx    Nối hook với View
│       ├── PortalView.tsx      Giao diện portal
│       └── usePortalViewModel.ts
├── models/
│   ├── types.ts                Lecture, Quiz, Question, Segment, Health
│   └── api.ts                  Đọc/ghi dữ liệu qua API; giữ revision và file thật
├── lib/
│   ├── http.ts                 fetch và xử lý lỗi HTTP
│   └── presentation.ts         Nhãn trạng thái, định dạng thời gian
├── content/vi.ts               Text tiếng Việt
└── tests/                      Kiểm thử Model và ViewModel
```

## Luồng hoạt động

```text
Page → Screen → View
          ↓       │ hành động của người dùng
      ViewModel ←─┘
          │ gọi Model
          ↓
        Model → HTTP → Backend
          │ dữ liệu hoặc lỗi
          ↓
      ViewModel → trạng thái mới → View cập nhật
```

Screen gọi hook một lần rồi truyền kết quả cho View:

```tsx
const vm = useReviewViewModel(props);
return <ReviewView vm={vm} />;
```

View chỉ đọc trạng thái, dựng JSX và chuyển sự kiện sang hành động:

```tsx
<button disabled={!vm.dirty || vm.busy} onClick={() => vm.action('save')}>
  {vi.review.save}
</button>
```

ViewModel quản lý trạng thái bằng React hooks: dữ liệu đang sửa, trạng thái bận, lỗi, polling, chọn nguồn và hành động lưu/duyệt. Model biết endpoint và cách gửi dữ liệu. Model không import View hoặc ViewModel. View không gọi HTTP hay tự quản lý quy trình bất đồng bộ.

Các ViewModel đọc dữ liệu nhận Model qua tham số tùy chọn, mặc định là API thật. Kiểm thử truyền Model giả để chủ động tạo lỗi và phản hồi chậm. Chỉ test sử dụng dữ liệu này; ứng dụng không thay file upload thật bằng fixture.

Thu âm là tương tác với thiết bị trình duyệt, được giữ trong `useCaptureViewModel` cùng vòng đời stream, timer và URL tải file. Chưa thêm tầng adapter/Clean Architecture cho MediaRecorder.

## Chỉnh ở đâu?

| Muốn sửa | File |
| --- | --- |
| Chữ hiển thị | `content/vi.ts` |
| Bố cục và cách trình bày | `*View.tsx`, `app/globals.css` |
| Hành vi nút, trạng thái, lỗi, polling | `use*ViewModel.ts` |
| Cấu trúc dữ liệu | `models/types.ts` |
| Endpoint hoặc dữ liệu gửi API | `models/api.ts` |
| Xử lý lỗi HTTP chung | `lib/http.ts` |
| Route | `app/**/page.tsx` |

Backend tiếp tục xác thực dữ liệu, nguồn, revision, phê duyệt và xuất bản. Các điều kiện khóa nút trên frontend chỉ hỗ trợ tương tác; backend vẫn là nơi thực thi quy tắc.

MVVM không tự tăng tốc độ render. Mục tiêu của thay đổi này là giúp chỉnh UI độc lập với logic tương tác, đồng thời kiểm tra các luồng dễ hơn. Chưa triển khai use case, repository interface hay dependency injection container của Clean Architecture.

## Kiểm tra

Chạy từ thư mục `frontend`:

```powershell
npm.cmd test
npm.cmd run typecheck
npm.cmd run build
```

Các bài test kiểm tra giữ chỉnh sửa khi lưu lỗi, revision gửi lên, retry xuất bản và chống gửi trùng, bảo vệ dữ liệu đã xuất bản, nguồn câu hỏi mới, giữ file thu thật khi upload lỗi, vòng đời polling, lỗi quyền thu âm và giải phóng stream thiếu audio.

Vẫn cần kiểm tra Chrome thực tế để xác nhận quyền chia sẻ tab, microphone và chất lượng audio. Test trình duyệt giả lập không thay thế kiểm tra thiết bị thật.
