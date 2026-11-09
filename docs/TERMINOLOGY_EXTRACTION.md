# So sánh trích xuất thuật ngữ TF-IDF và KeyBERT

Cập nhật ngày 10/11/2026. Module nhận các đơn vị tài liệu đã tiền xử lý, tạo
ứng viên và lưu bảng xếp hạng cùng bằng chứng nguồn.

## Tái sử dụng và quy tắc dữ liệu

- Tái sử dụng normalizer, stopwords ngôn ngữ, n-gram 1–4, min_df 1, max_df
  0,90, sublinear_tf và max_features 25000 từ notebook tài liệu hiện có.
- Điểm TF-IDF tổng hợp bằng tổng năm điểm đơn vị cao nhất, theo notebook cũ.
  Một corpus chỉ có một đơn vị dùng max_df 1,0 để hỗ trợ đầu vào nhỏ.
- Bổ sung lọc URL HTTP/HTTPS/www theo định dạng chung. Các acronym viết hoa
  2–4 chữ cái được tự phát hiện từ nguồn, giúp giữ thuật ngữ ngắn. Hai thay
  đổi này áp cùng chính sách vào tập ứng viên cho cả TF-IDF và KeyBERT.
- Corpus loại những đơn vị đang chờ review. Các đơn vị có cảnh báo cần
  `review.approved=true` để dùng sau kiểm duyệt. Các text trùng hoàn toàn
  sau chuẩn hóa khoảng trắng được tính một lần, mọi occurrence vẫn giữ nguồn.
- KeyBERT dùng đúng cùng tập ứng viên. Mỗi thuật ngữ lưu mọi vị trí tìm thấy
  trong text, gồm request key, source ID, unit ID, file/URL, trang/đề mục,
  span và bề mặt chữ gốc. Offset theo Unicode code points trong `unit.text`.
- Tập ứng viên được tạo từ nguồn tài liệu. Ground-truth audio và bản chép
  lời pilot được tách khỏi đầu vào của extractor.

## Model pretrained

Checkpoint dùng `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`,
revision `e8f8c211226b894fcb81acc59f3b34ba3efd5f42`, embeddings 384 chiều.
Đây là model multilingual được tải sẵn để chạy trên CPU offline.
[Model card chính thức](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2)

Model có max_seq_length 128 trong cấu hình checkpoint. Module chia text dài
thành cửa sổ token, encode mọi cửa sổ và lấy trung bình có trọng số số token.
Vector này được đưa vào KeyBERT cùng vector ứng viên. Đây là chính sách
pooling đã khai báo của thí nghiệm, cần giữ cố định khi so sánh.

Điểm KeyBERT là cosine similarity theo từng đơn vị, sau đó tổng hợp năm điểm
cao nhất như baseline. Điểm xếp hạng được diễn giải riêng cho từng phương pháp.
Chất lượng thuật ngữ cần nhãn đánh giá. Bước hiện tại dùng model frozen.
[KeyBERT API](https://maartengr.github.io/KeyBERT/api/keybert.html)

## Cài đặt và tải checkpoint

```powershell
Set-Location C:\project\duan
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-terminology.txt
.\.venv\Scripts\python.exe scripts\download_term_model.py --output artifacts\models\multilingual-minilm-e8f8c211
```

Lệnh tải checkpoint công khai đã pin revision, lưu các file cần thiết cùng
`checkpoint-manifest.json`. Loader kiểm tra SHA-256 từng file rồi nạp với
`local_files_only=True`, `trust_remote_code=False`, device CPU. Kết quả và
checkpoint nằm trong artifacts được Git ignore.

## Chạy so sánh

```powershell
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
.\.venv\Scripts\python.exe scripts\extract_document_terms.py artifacts\preprocessing\dsa --model-dir artifacts\models\multilingual-minilm-e8f8c211 --top-k 150
```

Mặc định CPU dùng bốn thread, có thể cấu hình bằng `--cpu-threads`.
Sau khi nhập nhãn review, thêm `--reviewed` để dùng revision mới. Công cụ
đối chiếu base_document_keys với batch tiền xử lý hiện tại trước khi dùng.
Quy trình nhập nhãn và tạo reference nằm trong
[hướng dẫn review và pilot](REVIEW_AND_STT_PILOT.md).

CLI in thư mục `artifacts/preprocessing/dsa/terminology/<request_key>/`.

| File | Nội dung |
|---|---|
| candidates.json | Tập ứng viên dùng chung |
| tfidf.json | Hạng, điểm và mọi occurrence theo TF-IDF |
| keybert.json | Hạng, điểm và mọi occurrence theo KeyBERT |
| rankings.csv | Bảng tổng hợp hai phương pháp |
| comparison.html | Bảng xem nhanh, nguồn đầu tiên của mỗi ứng viên |
| result.json | Corpus, checkpoint, phiên bản thư viện, thời gian và thống kê so sánh |
| manifest.json | Hash kiểm tra các file kết quả |

`comparison.jaccard` và intersection_count mô tả độ trùng giữa hai bảng top-k.
Việc đánh giá precision/recall thuật ngữ cần nhãn. Một số ứng viên có thể là
tiêu đề, caption hoặc cụm chữ chung. Cần đánh giá tính chuyên ngành và mức
liên quan trước khi dùng cho correction. Mapping Anh–Việt và ảnh hưởng tới
WER/CER của STT thuộc các thí nghiệm tiếp theo.

## Kết quả chạy thật ngày 10/11/2026

Đã chạy trên Windows, Python 3.14.7 và Torch 2.11.0 CPU, dùng bốn thread.
Corpus gồm bốn PDF và hai trang Princeton đã lưu. Có 250 đơn vị đủ điều kiện,
222 đơn vị sau gộp text trùng và 21 đơn vị chờ review được loại khỏi xếp hạng.

| Đại lượng | Kết quả |
|---|---|
| Ứng viên dùng chung | 11.804 |
| Số hạng lưu mỗi phương pháp | 150 |
| Thời gian TF-IDF | 1,50 giây |
| Thời gian nạp model | 2,36 giây |
| Thời gian xếp hạng KeyBERT | 94,10 giây |
| Cửa sổ token đã encode | 302 |
| Giao hai bảng top-150 | 65 ứng viên |
| Jaccard hai bảng top-150 | 0,2766 |

Kết quả nằm trong
`artifacts/preprocessing/dsa/terminology/de1d63632ab2a9990c82cf286e177604b11ae950ffe561c7a415f43764d12743/`.
Đã kiểm tra 5.012 occurrence trong hai bảng xếp hạng khớp span và text nguồn,
cùng mọi ứng viên có trong corpus đủ điều kiện. Lượt chạy tiếp theo với hai
biến offline bật đã dùng lại đúng cache. Biên bản kiểm tra và thời gian gốc
nằm tại `artifacts/preprocessing/dsa/research-preparation-validation.json`.

Loader ghi cảnh báo `embeddings.position_ids` là UNEXPECTED. Mã BertModel
đang cài đăng ký position_ids như buffer `persistent=False`. Điều này phù hợp
với khác biệt lưu buffer giữa phiên bản checkpoint và thư viện. Lượt encode
thật đã trả vector hữu hạn. Log được giữ trong
`artifacts/preprocessing/dsa/terminology-offline-validation.log` để đối chiếu.

Các số liệu trên xác nhận khả năng chạy và truy nguồn. Nhãn thuật ngữ và
reference audio đang chờ người dùng review, nên chưa có kết quả chất lượng
trích xuất hoặc mức cải thiện STT từ module này.

### Chạy lại sau phản hồi về dấu đầu dòng và hình

Đã nhập nhận xét tám trang vào revision
`b639194f932ee470319a12fc0618d1600d8eccbb18e6b0fc1e07c68a98c11bc5`.
Codex chép và chuẩn hóa hai trang danh sách từ ảnh theo phân cấp mà người
dùng xác nhận. Sáu trang sơ đồ cần xử lý hình và 13 trang pending tiếp tục
được loại khỏi corpus. Cách đối chiếu và CSV để tiếp tục review nằm trong
[hướng dẫn review](REVIEW_AND_STT_PILOT.md).

Lượt chạy thật với `--reviewed` và chế độ offline có 252 đơn vị đủ điều kiện,
224 text sau gộp trùng và 11.852 ứng viên chung. TF-IDF mất 1,70 giây,
KeyBERT mất 92,89 giây, thời gian nạp model riêng là 2,48 giây trên CPU.
Kết quả lưu tại
`artifacts/preprocessing/dsa/terminology/c946f7fc6a61e69f418d18586da674b991d9f963a1636596b161ecc15204b9fe/`.

Đã kiểm tra 5.037 occurrence trong hai bảng top-150, gồm 26 occurrence từ
hai trang danh sách đã chuẩn hóa. Mọi occurrence đều thuộc đơn vị đủ điều kiện
và khớp span nguồn. Biên bản nằm tại
`artifacts/preprocessing/dsa-review-feedback-v2/validation.json`.
Các kết quả này tiếp tục ở trạng thái candidate_preview.

## Kiến trúc và kiểm thử

```text
terminology/
  domain.py           # KeywordRanker và điểm theo đơn vị nguồn
  checkpoint.py       # Kiểm SHA-256 checkpoint offline
  text.py             # Chuẩn hóa, acronym và token có offset nguồn
  infrastructure.py   # TF-IDF và KeyBERT pretrained adapters
  services.py         # Chọn corpus, xếp hạng, provenance và cache
```

Test kiểm tra chung tập ứng viên, offset Unicode/apostrophe, nguồn mọi
thuật ngữ, loại URL, loại đơn vị chờ review, checkpoint sai hash, dùng revision
review đã xác nhận và pooling text dài. Fixture ranker chỉ dùng trong test.
Luồng CLI sử dụng checkpoint pretrained thật và báo lỗi khi model không khả dụng.
