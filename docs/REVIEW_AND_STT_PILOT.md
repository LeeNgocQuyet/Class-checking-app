# Chuẩn bị review và chép lời audio

Cập nhật ngày 10/11/2026. Bộ file local đã được tạo để review và chép lời.

Người dùng đã cung cấp nhận xét đại diện cho các nhóm lỗi tài liệu. Codex
đã đối chiếu ảnh của 13 trang còn lại và xếp vào các nhóm lỗi tương tự.
Phần đầu vào cần người dùng bổ sung hiện tại là lời chép đúng của audio pilot.
Những trạng thái chờ xử lý hình bên dưới thuộc công việc kỹ thuật của hệ thống.

## Review tài liệu

Thư mục `artifacts/preprocessing/dsa-review-ocr-v1/` có `review.html`,
`review.csv` và `review.json`. HTML nhúng sẵn ảnh của 21 trang, có text
native, text OCR và bản đang lưu. Đây là bộ xuất nguồn ban đầu. Revision mới
nhất dùng CSV tại `artifacts/preprocessing/dsa-review-feedback-v3/` và báo cáo
`scope-update.html` trong cùng thư mục.

Trong CSV, điền ba cột `decision`, `review_text`, `notes`. Các cột nguồn,
ID và text đối chiếu được giữ để kiểm tra phiên bản.

| decision | Cách dùng |
|---|---|
| pending | Tiếp tục chờ review |
| keep_native | Xác nhận text native dùng được |
| accept_ocr | Xác nhận text OCR dùng được |
| edit_text | Ghi lại đúng chữ trong ảnh vào review_text |
| needs_visual_review | Còn cần kiểm tra ảnh hoặc sơ đồ |

Có thể điền từng phần, để các dòng còn lại ở `pending`. Nếu OCR rỗng, chọn
native hoặc nhập text đã xác minh bằng `edit_text`. Những nhận xét về nội dung
kiến thức được ghi riêng trong notes. Công cụ lưu người review khi áp quyết định.

Kiểm tra file đã điền bằng lệnh sau.

```powershell
Set-Location C:\project\duan
.\.venv\Scripts\python.exe scripts\import_document_review.py artifacts\preprocessing\dsa artifacts\preprocessing\dsa-review-feedback-v3 --check-only
```

Khi có quyết định đã xác nhận, nhập vào một revision riêng.

```powershell
.\.venv\Scripts\python.exe scripts\import_document_review.py artifacts\preprocessing\dsa artifacts\preprocessing\dsa-review-feedback-v3 --reviewer "Tên tác nhân xử lý"
```

Lệnh kiểm tra source ID, request key và review_basis theo cache gốc. Nếu nguồn
hoặc cấu hình tiền xử lý đổi, cần xuất bộ review cho revision hiện tại. Cột
native/OCR/source thay đổi sẽ tạo lỗi rõ ràng, để sửa nội dung qua `review_text`.

Kết quả áp review được lưu thành bản mới trong `documents/` và báo cáo
`reviewed-batch-*.json`, được chọn bằng `reviewed-latest.json`. Mỗi lần nhập
là snapshot toàn bộ CSV hiện có. Các dòng pending hoặc bị bỏ khỏi CSV tiếp
tục theo trạng thái gốc. Đặt lại pending rồi nhập với tên reviewer sẽ tạo
revision mới bỏ lựa chọn đã xác nhận trước đó. Những revision cũ vẫn có mã
định danh để đối chiếu. Lần nhập đầu toàn pending chỉ báo trạng thái chờ review.

### Phản hồi về hình và dấu đầu dòng ngày 10/11/2026

Đã đối chiếu tám trang theo nhận xét người dùng với ảnh render từ PDF. Bộ
`artifacts/preprocessing/dsa-review-feedback-v2/` chứa `feedback.html`,
`feedback.json` và CSV đủ 21 dòng để tiếp tục review. Các bản chuẩn hóa chữ
do Codex chép theo ảnh và phân cấp dấu đầu dòng mà người dùng đã xác nhận.
Tác nhân này được ghi trong reviewer và notes của revision.

| Nguồn và trang | Quyết định đã nhập |
|---|---|
| Lec05_BinarySearchTrees.pdf, trang 4 và 18 | edit_text, chuẩn hóa danh sách hai cấp |
| 21ElementarySorts.pdf, trang 30 | needs_visual_review, bảng trace |
| Lec05_BinarySearchTrees.pdf, trang 3 và 19 | needs_visual_review, sơ đồ cây |
| Lec06_Sorting_VN.pdf, trang 4, 13 và 19 | needs_visual_review, sơ đồ các bước sắp xếp |

Lượt feedback-v2 có hai trang văn bản đã chuẩn hóa, sáu trang cần xử lý cấu trúc
hình và 13 trang pending. Sau khi người dùng làm rõ phạm vi nhận xét, Codex đã
kiểm tra ảnh của 13 trang còn lại. Các trang này cũng có lỗi thiếu quan hệ trong
hình, OCR trộn ký tự mô phỏng hoặc nhận sai dấu đầu dòng. Lượt feedback-v3 hiện
có hai trang văn bản đã chuẩn hóa và 19 trang `needs_visual_review`, với đầy đủ
nhóm lỗi và tác nhân đối chiếu. Số trang chưa được phân nhóm là 0.

Cả 19 trang cần xử lý kỹ thuật tiếp tục được loại khỏi corpus thuật ngữ khi
chạy `--reviewed`. Tập 252 đơn vị văn bản đủ điều kiện khớp hoàn toàn với lượt
feedback-v2. Nhận xét của người dùng đã được ghi nhận theo nhóm lỗi. Những
trường hợp mới có nội dung mơ hồ sẽ được gom thành câu hỏi cụ thể khi cần.

Ở trang 19 của Lec06, một số dãy số có trong text native nhưng không hiện
trong các ô trống của ảnh render. Quan sát này được ghi bằng nhãn
`native_visible_text_mismatch`. Đọc native và đếm ký tự chưa đủ để xác nhận
nội dung mà người xem nhìn thấy trên slide.

Quy tắc xử lý chung cho các môn được áp như sau.

- Với danh sách, `edit_text` giữ nguyên chữ và công thức, biểu diễn dấu đầu
  dòng bằng `-` và thụt lề. Bản sửa ở raw_text giữ dòng và cấp danh sách.
  Trường text phục vụ thuật ngữ vẫn chuẩn hóa khoảng trắng theo workflow hiện có.
- Với sơ đồ, cây và bảng mô phỏng, `needs_visual_review` giữ ảnh và đánh dấu
  văn bản cả trang chưa đủ điều kiện. Chữ đọc được riêng lẻ chưa mô tả quan hệ
  giữa các nút, thứ tự bước hoặc ý nghĩa màu sắc.
- Những ký hiệu OCR thành `=`, `@`, `#`, `$` có thể là dấu đầu dòng hoặc có
  nghĩa trong công thức, code và hình. Lượt này sửa theo ảnh từng trang và
  lưu nguồn quyết định. Công cụ chưa có bộ phân tích bố cục để tự phân biệt.

Nhánh xử lý hình tiếp theo cần lưu vùng và tọa độ, nhãn chữ trong vùng,
quan hệ giữa các vùng và trạng thái xác minh. Mô tả suy ra từ hình cần trường
riêng cùng model/phiên bản và ảnh bằng chứng. Trích xuất thuật ngữ có thể dùng
phần chữ đã xác minh khi pipeline hỗ trợ tách theo vùng. Hiện tại đơn vị kiểm
duyệt vẫn là cả trang, nên 19 trang có nội dung hình còn chờ xử lý kỹ thuật.

## Chép lời audio pilot

Thư mục `artifacts/stt-pilot/dsa-v1/` có sáu WAV, tổng cộng sáu phút.

| File | Nguồn | Khoảng audio chuẩn hóa |
|---|---|---|
| clip-01.wav | Video buổi 7 | 10 phút 00 đến 11 phút 00 |
| clip-02.wav | Video buổi 7 | 30 phút 00 đến 31 phút 00 |
| clip-03.wav | Video buổi 7 | 60 phút 00 đến 61 phút 00 |
| clip-04.wav | Video tuần 10 | 10 phút 00 đến 11 phút 00 |
| clip-05.wav | Video tuần 10 | 30 phút 00 đến 31 phút 00 |
| clip-06.wav | Video tuần 10 | 60 phút 00 đến 61 phút 00 |

1. Mở `listen.html`, nghe từng đoạn hoặc phát WAV trong `audio/`.
2. Điền lời đọc vào `references/clip-01.txt` đến `clip-06.txt` bằng UTF-8.
3. Giữ lời nói thực tế, gồm lặp từ, ngập ngừng và chỗ nói nhầm. Ghi phần hiệu
   đính kiến thức riêng trong `annotations.csv`.
4. Thống nhất cách viết số, tên chữ cái, ký hiệu và thuật ngữ Anh–Việt, ghi
   quy ước trong notes. Nếu chưa nghe rõ, ghi notes và giữ trạng thái pending.
5. Sau khi nghe và xác nhận, đặt `audio_reviewed=yes`, `reference_status=confirmed`.
6. Điền `speaker_id` khi xác định được người nói. `suspected_speaker_error`
   nhận `unknown`, `yes` hoặc `no`.

Mốc cắt được chọn theo cửa sổ thời gian cố định, cần nghe kiểm tra ranh giới
từ. Bản chép lời ban đầu để trống. Model predictions và tài liệu tham khảo
được tách khỏi bước tạo reference.

Kiểm tra tiến độ điền reference bằng lệnh sau.

```powershell
.\.venv\Scripts\python.exe scripts\stt_pilot.py check artifacts\stt-pilot\dsa-v1
```

Lệnh kiểm tra hash WAV/PCM, định dạng và mốc nguồn. Reference được tính ready
khi có text, đã nghe audio và được người chép xác nhận. Kết quả ban đầu là
`ready_count=0` trên sáu đoạn. Reference phục vụ đánh giá riêng với inference
và thuật ngữ từ tài liệu.

Để tạo bộ pilot mới, dùng thư mục output mới.

```powershell
.\.venv\Scripts\python.exe scripts\stt_pilot.py prepare artifacts\preprocessing\dsa --output artifacts\stt-pilot\dsa-v2
```

Mặc định dùng mốc 600, 1800, 3600 giây và đoạn 60 giây trên mỗi media trong
batch. `--starts` và `--seconds` có thể chọn khoảng khác. Công cụ ghép đúng
mẫu PCM từ các chunk đã chuẩn hóa và bảo toàn các file chép lời đã có bằng
việc yêu cầu output mới.

## Phạm vi đánh giá

Đây là pilot phát triển từ hai video cùng môn. Speaker và ranh giới lời nói
cần xác nhận. Thiết kế train/dev/test và đánh giá transfer theo môn/người nói
sẽ dùng thêm dữ liệu độc lập khi sẵn sàng. Các đoạn Giải tích cũ giữ giao thức
reference riêng của thí nghiệm trước.

Các công cụ hiện chạy qua CLI local. Workflow nhập review/chép lời trên
frontend và tích hợp worker sẽ tiếp tục dựa trên những service này.
