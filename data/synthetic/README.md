# data/synthetic – Dữ liệu tổng hợp

Sinh bằng `py scripts\gen_synthetic.py`.

## Các file

- **`text_dataset.csv`**: 40 kịch bản × 30 biến thể = 1.200 câu.
  - Gồm 21 kịch bản lừa đảo (có 5 kịch bản "tinh vi", ít từ khóa) và 19 kịch bản bình thường (có 10 "mẫu khó" chứa từ nhạy cảm).
  - Các cột: `id,text,label,template_id,kind,source`.
- **`audio/*.wav` + `audio_manifest.csv`** (tùy chọn, `--tts sapi`): giọng đọc Windows, đã hạ xuống 8 kHz và thêm nhiễu để giống điện thoại hơn.

## ⚠ Giới hạn: phải ghi rõ trong báo cáo

- **Câu sinh từ kịch bản** thì lặp cấu trúc. Chia train/val ngẫu nhiên theo câu sẽ rò rỉ kịch bản và cho điểm 99% "giả". Phải chia theo `template_id`; `scripts/train_baseline.py` đã làm như vậy.
- **Giọng TTS** đều đều, phát âm chuẩn, không cảm xúc, không nói chen. Âm thanh thật qua tổng đài khác hẳn.
- **Kết quả trên dữ liệu tổng hợp chỉ là kiểm tra luồng chạy**, không phải độ chính xác thật. Số liệu chính đặt trong báo cáo phải lấy từ `data/test_separate`.
