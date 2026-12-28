#  Viết báo cáo đồ án VishGuard

Đường dẫn file trong tài liệu này tính từ thư mục gốc dự án.

## Mục lục

- Chương 1. Mở đầu
- Chương 2. Cơ sở lý thuyết
- Chương 3. Phân tích và thiết kế
- Chương 4. Cài đặt
- Chương 5. Thực nghiệm và đánh giá
- Chương 6. Bảo mật, quyền riêng tư và đạo đức
- Chương 7. Kết luận và hướng phát triển
- Checklist trước khi nộp

## Chương 1. Mở đầu 

- **Bối cảnh**: lừa đảo qua điện thoại tại Việt Nam, các kiểu phổ biến (mạo danh công an/ngân hàng, đòi OTP, cài ứng dụng điều khiển từ xa, deepfake giọng nói).
  - Trích số liệu từ nguồn chính thống: Bộ Công an, NHNN, báo chí. Ghi nguồn đầy đủ.
- **Vấn đề**: nhân viên tổng đài và khách hàng bị thao túng tâm lý trong thời gian ngắn.
- **Mục tiêu**: công cụ **hỗ trợ** nhân viên (human-in-the-loop), cảnh báo 3 mức, giải thích được lý do.
- **Phạm vi**:
  - Giả lập VoIP bằng micro hoặc file.
  - Tiếng Việt.
  - Chỉ phục vụ phòng thủ.
  - Không tự động chặn cuộc gọi.
- **Đóng góp**: kiến trúc nhiều tầng có dự phòng, luật dùng chung JS/Python, fusion ưu tiên giảm báo nhầm, module C++ có fallback.

## Chương 2. Cơ sở lý thuyết 

1. **Kỹ thuật xã hội và vishing**: các nguyên lý thao túng (quyền lực, khẩn cấp, khan hiếm, cô lập).
   - Ánh xạ sang các nhóm dấu hiệu trong `scam_patterns.json`: impersonation, urgency, credential, money_transfer, remote_access, threat, lure.
2. **Xử lý tín hiệu âm thanh**:
   - Lấy mẫu, khung, cửa sổ Hann, FFT.
   - RMS và VAD theo năng lượng.
   - ZCR, spectral centroid.
   - MFCC: mel, log, DCT. Vẽ sơ đồ khối.
3. **Nhận dạng giọng nói**: Whisper (encoder-decoder, đa ngôn ngữ), faster-whisper/CTranslate2, lượng tử hóa int8.
4. **Phân loại văn bản**:
   - TF-IDF + Logistic Regression.
   - Transformer, PhoBERT (vì sao cần tách từ).
5. **Phát hiện giọng tổng hợp**: tổng quan anti-spoofing (ASVspoof).
   - Nói rõ: cách làm trong đồ án chỉ là **heuristic** (độ biến thiên cao độ, khoảng lặng số, độ mượt phổ), không phải mô hình chống giả mạo.
6. **Bảo mật web**: OWASP Top 10 liên quan (Injection, XSS, CSRF, Broken Auth); JWT HS256.

## Chương 3. Phân tích và thiết kế 

- **Yêu cầu chức năng / phi chức năng**: độ trễ, giảm báo nhầm, quyền riêng tư, chạy trên CPU.
- **Kiến trúc**: lấy sơ đồ trong `README.md`, vẽ lại bằng draw.io.
  - Giải thích 6 quy tắc kiến trúc và **lý do** của từng quy tắc.
- **Sơ đồ tuần tự**:
  - (a) đăng nhập → xin token → mở WebSocket → nhận điểm;
  - (b) Python sập → chuyển sang luật → tự kết nối lại.
- **CSDL**: ERD 7 bảng (`database/schema.sql`); giải thích khóa ngoại, chỉ mục theo thời gian/mức rủi ro, vì sao lưu HMAC số điện thoại.
- **Hợp đồng API**: bảng trong README.
- **Thuật toán fusion** (`ai_service/fusion.py`): viết dạng giả mã.
  - Nêu lý do bỏ trung bình có trọng số: điểm văn bản 90 với giọng bình thường sẽ tụt còn 63 → bỏ sót.

## Chương 4. Cài đặt 

Mỗi giai đoạn chụp màn hình và trích **đoạn code ngắn, tiêu biểu** (không dán cả file):

| Giai đoạn | Nên trích |
|---|---|
| GĐ1 | `rules.js` → `analyze()`; `pcm-worklet.js` (hạ tần số lấy mẫu); `audio.js` (vẽ phổ) |
| GĐ2 | `auth.php` → `attempt_login()` (khóa tạm, chống dò tài khoản); `save_call.php` (upsert + cảnh báo khi tăng mức) |
| GĐ3 | `main.py` → `analyze_core()`; `security.py` → `verify_token()`; luồng WebSocket |
| GĐ4 | `mfcc.cpp` (mel Slaney + DCT); `bindings.cpp` (nhả GIL); `audio_features.py` (fallback 3 tầng) |
| GĐ5 | `external_api.py` (điều kiện bật, chỉ gửi văn bản đã che); `evaluate.py` |

## Chương 5. Thực nghiệm và đánh giá – QUAN TRỌNG NHẤT

### 5.1 Dữ liệu – phải nói thẳng

- **Dữ liệu train** là **tổng hợp**: 40 kịch bản × 30 biến thể (`scripts/gen_synthetic.py`), có mẫu khó cho cả hai lớp.
- **Chia train/val theo kịch bản** (`GroupShuffleSplit`). So sánh thêm với cách chia ngẫu nhiên để **minh họa hiện tượng rò rỉ**: điểm cao "giả".
- **Tập kiểm thử khác nguồn** (`data/test_separate`): nêu cách soạn, số mẫu, hạn chế (vẫn do nhóm viết, ít mẫu).
- **Giọng TTS** khác giọng thật: không dùng để kết luận về phần âm thanh.

### 5.2 Bảng kết quả (lấy từ `data/eval_report.md`)

| Hệ thống | Precision | Recall | F1 | FPR |
|---|---|---|---|---|
| Chỉ luật từ khóa | | | | |
| TF-IDF + LR (+ luật) | | | | |
| PhoBERT (+ luật) | | | | |

- Báo cáo ở **hai ngưỡng**: ≥ trung bình và cao. Ghi **khoảng tin cậy 95%**.
- **Đọc FPR trước**, vì giảm báo nhầm là ưu tiên của hệ thống.
- Kết quả hiện có của bộ luật trên tập riêng: precision 75%, recall 15%, FPR 5%. Đây là ví dụ tốt cho thấy luật "an toàn nhưng bỏ sót nhiều".

### 5.3 Phân tích lỗi

Dùng danh sách mẫu sai trong `eval_report.md`:

- **Bỏ sót**: kịch bản diễn đạt khác từ khóa (giả điện lực, nhiệm vụ online, bắt cóc online).
- **Báo nhầm**: khách hàng **kể lại** việc bị lừa (có từ "công an", "chuyển tiền").
- Đề xuất cách khắc phục cho từng loại.

### 5.4 Hiệu năng

- **Độ trễ mỗi đoạn**: trường `latency_ms` trong phản hồi.
- **Hệ số thời gian thực** (RTF) của Whisper `base`/`small` trên máy của bạn.
- **Tốc độ C++ / NumPy / Librosa**: lấy từ `cpp_audio/tests/test_audio_core.py`.
- **Thử nghiệm fallback**: tắt Python, xóa `.pyd`, ghi lại hành vi.

### 5.5 Cảnh báo "kết quả quá đẹp"

Nếu bất kỳ con số nào ≥ 97%, hãy viết rõ lý do nghi ngờ (học thuộc kịch bản, test giống train). **Không** trình bày như độ chính xác thật.

## Chương 6. Bảo mật, quyền riêng tư và đạo đức 

- **Bảo mật web**: bảng biện pháp trong README, đối chiếu với OWASP.
- **Nghị định 13/2023/NĐ-CP**: thông báo ghi âm, sự đồng ý, tối thiểu hóa dữ liệu, ẩn danh, thời hạn lưu (90 ngày), quyền của chủ thể dữ liệu.
- **Web Speech API** gửi âm thanh ra ngoài, nên chỉ dùng để demo.
- **Tầng API ngoài** tắt mặc định; điều kiện để bật; chỉ gửi văn bản đã che.
- **Rủi ro lạm dụng và cách hạn chế**:
  - Hệ thống chỉ cảnh báo, không chặn.
  - Không chấm điểm "con người", chỉ chấm nội dung cuộc gọi.
  - Báo nhầm có thể làm phiền khách hàng thật → quyết định cuối cùng thuộc về nhân viên.

## Chương 7. Kết luận và hướng phát triển 

- **Đạt được** gì, **chưa đạt** gì (trung thực).
- **Hướng phát triển**:
  - Dữ liệu thật có đồng ý.
  - Tách người nói (diarization) để biết câu nào của người gọi.
  - Mô hình anti-spoofing được huấn luyện (ASVspoof).
  - Tích hợp VoIP thật (SIP/WebRTC).
  - Hiệu chỉnh ngưỡng theo phản hồi "báo nhầm" của nhân viên.

---

## Checklist trước khi nộp

- [ ] Mọi con số đều có nguồn (file, lệnh chạy, ngày chạy).
- [ ] Đã nói rõ dữ liệu tổng hợp ≠ dữ liệu thật, và tập test vẫn do nhóm soạn.
- [ ] Không có ảnh chụp chứa khóa bí mật (`config.local.php`, `.env`) hay dữ liệu cá nhân thật.
- [ ] Đã đổi mật khẩu demo trước khi chụp màn hình.
- [ ] Phụ lục: hướng dẫn cài đặt (README), danh sách API, schema.
