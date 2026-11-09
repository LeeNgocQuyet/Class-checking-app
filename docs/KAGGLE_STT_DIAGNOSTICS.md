# Chẩn đoán transcript sai nội dung — 05/11/2026

Người dùng nghe WAV và phản hồi nội dung sai khoảng 70%. Đây là ước lượng thủ
công của toàn đoạn. Sau đó người dùng cung cấp reference cho 0–31 giây và xác
nhận cách đọc công thức; việc chấm đoạn này được lưu riêng, không lấy transcript
60 giây chấm với reference 31 giây. **Chất lượng demo v2 hiện chưa đạt.**

## Đã kiểm tra và thực nghiệm

1. WAV input và hai WAV output demo v2 giống nhau theo từng mẫu PCM: 16 kHz,
   mono, 60 giây. Peak 0,4685; RMS 0,04964; không có mẫu clipping >= 0,999.
   Điều này loại trừ việc các bước chuẩn bị/lưu audio trong demo v2 đã đổi mẫu
   của WAV input; chưa loại trừ chất lượng thu âm kém, nhiễu hoặc khó nghe.
2. Model và processor cùng lấy từ `vinai/PhoWhisper-base`, revision
   `7ebdb9e88f5cc5271fb88f4d642c82ff9388650e`.
3. Log demo có cảnh báo `chunk_length_s` cho seq2seq và tự nhận diện ngôn ngữ.
   Không coi cảnh báo là bằng chứng nguyên nhân; chạy đối chứng để kiểm tra.
4. Tạo notebook riêng tư độc lập:
   <https://www.kaggle.com/code/quyetlengoc/kltn-phowhisper-diagnostics-20261105>.
   Version 1 có trạng thái `COMPLETE`; metadata thực tế báo Tesla T4, cuda:0,
   FP16. Cùng input hash với demo v2, không dùng prompt thuật ngữ hay fine-tuning.

## Kết quả ba cấu hình trên cùng audio 60 giây

| Cấu hình | Kết quả quan sát | Kết luận được phép |
|---|---|---|
| A: pipeline 25 giây, tự nhận ngôn ngữ | Tái hiện chính xác transcript demo v2; có một ký tự U+FFFD | Lỗi nội dung tái lập được |
| B: pipeline 25 giây, `language='vi'`, `task='transcribe'` | Transcript giống hệt A, vẫn có U+FFFD | Chỉ định tiếng Việt chưa khắc phục lỗi trên audio này |
| C: `processor` + `model.generate`, từng đoạn 20 giây, tiếng Việt, greedy | Transcript khác A/B; không có U+FFFD, vẫn nhiều cụm bất thường | Chưa chứng minh độ chính xác tăng; cần đối chiếu ground truth |

C thay đổi cả cách chia đoạn và đường giải mã nên chưa tách tác động của từng
yếu tố. Ranh giới 20 giây có thể cắt câu. Không tự chọn C làm bản sửa thành công.
Thời gian chạy lần lượt chịu hiệu ứng warm-up nên không dùng để xếp hạng tốc độ.

Các file thực tế đã tải:

- [JSON đầy đủ](../artifacts/kaggle-demo/diagnostics-v1/phowhisper_diagnostics/20261105T054118Z-70c7bc95/diagnostics.json).
- [A — cấu hình cũ](../artifacts/kaggle-demo/diagnostics-v1/phowhisper_diagnostics/20261105T054118Z-70c7bc95/A_pipeline25_auto.txt).
- [B — chỉ định tiếng Việt](../artifacts/kaggle-demo/diagnostics-v1/phowhisper_diagnostics/20261105T054118Z-70c7bc95/B_pipeline25_vi.txt).
- [C — giải mã trực tiếp](../artifacts/kaggle-demo/diagnostics-v1/phowhisper_diagnostics/20261105T054118Z-70c7bc95/C_direct20_vi_greedy.txt).

Để chép chuẩn từng phần, đã tách WAV không thay mẫu PCM:

- [0–20 giây của input](../artifacts/kaggle-demo/reference-audio/input_00_20s.wav),
  tương ứng giây 30–50 trong video gốc.
- [20–40 giây của input](../artifacts/kaggle-demo/reference-audio/input_20_40s.wav).
- [40–60 giây của input](../artifacts/kaggle-demo/reference-audio/input_40_60s.wav).

Không lấy transcript của bất kỳ cấu hình/model nào làm ground truth. Không thêm
danh sách thuật ngữ Giải tích hoặc sửa tay output rồi nhận là model đã tốt hơn.

## Reference bổ sung và bước đánh giá tiếp theo

Đã nhận bản chép chuẩn cho 0–31 giây và xác nhận cách đọc công thức. Bản nguyên
văn có ký hiệu và bản lời đọc được lưu riêng dưới `data/references/`, không đưa
vào prompt hoặc upload cùng notebook inference. Bộ chấm giữ dấu tiếng Việt,
chuẩn hóa Unicode/case/dấu câu đối xứng cho mọi model, xuất số lỗi bỏ/thêm/thay
và alignment từng token. Không điều chỉnh quy tắc riêng để ưu ái model.

Đã bổ sung Whisper-large-v3-turbo và PhoWhisper-medium làm đối chứng pretrained
trên cùng đoạn 31 giây. Theo bản lời đọc đã xác nhận: base pipeline WER 56,39%,
turbo pipeline 42,86%, medium pipeline 37,59%; vẫn chưa đạt chất lượng demo.
Xem [STT_REFERENCE31_EVALUATION.md](STT_REFERENCE31_EVALUATION.md) để biết phạm vi,
quy tắc chuẩn hóa và cả 9 cấu hình. Chưa thay model của demo chính, chưa đổi thư
viện hay fine-tune. Chưa xác
định nguyên nhân chính là chất lượng nguồn, giới hạn PhoWhisper-base hay giải
mã. Không mặc định thêm KeyBERT/PDF sẽ sửa được lỗi nhận dạng nền hiện tại.

Baseline gốc, source demo v2 và output nguyên bản được giữ nguyên. Tài liệu và
trang đầu bộ dự phòng đã ghi rõ chất lượng nội dung chưa đạt; pipeline vẫn thực
thi thành công về kỹ thuật.
