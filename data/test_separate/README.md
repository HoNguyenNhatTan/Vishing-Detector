# data/test_separate – Tập kiểm thử KHÁC NGUỒN

**Không bao giờ dùng thư mục này để train hay chỉnh ngưỡng.** Chỉ dùng để báo cáo kết quả cuối.

## Hiện có

`test_text.csv` – 40 câu (20 lừa đảo, 20 bình thường), cột `id,text,label,source,note`:

| source | Ý nghĩa |
|---|---|
| `paraphrase_news` | Diễn đạt lại (không chép nguyên văn) các kiểu lừa đảo thường được báo chí, cơ quan chức năng cảnh báo |
| `paraphrase_roleplay` | Kịch bản nhắm vào nhân viên tổng đài (ép bỏ quy trình, đòi mật khẩu nội bộ) |
| `roleplay_legit` | Cuộc gọi chăm sóc khách hàng bình thường, gồm nhiều **mẫu khó** có từ "OTP", "mật khẩu", "chuyển tiền", "công an" |

## Hạn chế cần ghi trong báo cáo

- Tập này vẫn do người viết code soạn, chỉ khác **cách diễn đạt** và **kịch bản** so với dữ liệu tổng hợp, nên **chưa độc lập hoàn toàn**.
- Các câu viết ra thường "sạch" hơn lời nói thật: không ngắt quãng, không lỗi nhận dạng giọng nói.
- 40 mẫu là quá ít. Khoảng tin cậy 95% của precision/recall rộng cỡ ±15%, `scripts/evaluate.py` có in ra.

## Nên bổ sung (theo thứ tự giá trị)

1. **Ghi âm nhập vai**: nhờ 5–10 bạn cùng lớp đóng vai kẻ gian và nhân viên, nói tự nhiên theo **tình huống** (không đọc kịch bản), ghi bằng điện thoại.
   - Có phiếu đồng ý ghi âm.
   - Không dùng thông tin thật.
   - Đặt file vào `data/test_separate/audio/` và lập `audio_manifest.csv` với các cột `path,label,source`.
2. **Lời thoại công khai**: các đoạn cuộc gọi lừa đảo mà cơ quan chức năng hoặc báo chí đã công bố để cảnh báo.
   - Chỉ chép lại phần lời thoại.
   - Che thông tin cá nhân.
   - Ghi nguồn ở cột `note`.
3. **Cuộc gọi hợp lệ**: kịch bản chăm sóc khách hàng thực tế mà bạn tự đóng vai.
