# Kịch bản demo trước hội đồng (~10 phút)

## Chuẩn bị (trước giờ demo 30 phút)

1. **Bật** Apache + MySQL trong XAMPP. Chạy `tools\run_ai.ps1` và đợi log báo "Sẵn sàng".
2. **Mở Chrome** tới `http://localhost/vishing/`, đăng nhập `nv01`. Mở thêm một tab đăng nhập `admin` (dùng cửa sổ ẩn danh).
3. **Kiểm tra** `http://127.0.0.1:8000/health`: `stt` phải là whisper, `text` là baseline-tfidf hoặc phobert, `audio` là cpp hoặc librosa.
4. **Chuẩn bị 2 file WAV** (tự ghi âm giọng bạn bè, có phiếu đồng ý):
   - (a) cuộc gọi bình thường hỏi lãi suất;
   - (b) cuộc gọi lừa đảo leo thang: mạo danh → đe dọa → đòi OTP.
5. **Tắt thông báo** trên máy, chỉnh micro ở mức vừa.

## Phần 1 – Giới thiệu (1 phút)

"VishGuard hỗ trợ nhân viên tổng đài nhận diện lừa đảo qua điện thoại. Hệ thống **không thay** nhân viên: nó chấm điểm, giải thích lý do, gợi ý xử lý. Quyết định cuối cùng vẫn là của con người."

## Phần 2 – Cuộc gọi bình thường (1,5 phút)

1. Vào trang **Giám sát cuộc gọi**, tick ô *đã thông báo ghi âm*. Nhấn mạnh: không tick thì không bắt đầu được (Nghị định 13).
2. Chọn **File audio** (a) và bấm *Bắt đầu*.
3. Chỉ cho hội đồng xem:
   - phổ tần số nhảy theo giọng;
   - lời thoại Whisper hiện ra theo từng đoạn 4 giây;
   - đèn **xanh**.
4. Kết thúc → chọn *Bình thường*.

## Phần 3 – Cuộc gọi lừa đảo leo thang (2,5 phút)

1. Chọn **Micro**, bật Web Speech (nói rõ: chỉ demo, âm thanh đi qua Google), rồi nói lần lượt:
   - "Alo, tôi là cán bộ công an quận, anh đang liên quan đến một vụ án." → **vàng**: mạo danh + đe dọa.
   - "Anh phải giữ bí mật điều tra, không được nói với ai." → điểm tăng.
   - "Anh đọc mã OTP vừa gửi về điện thoại ngay lập tức." → **đỏ**, banner cảnh báo cao, gợi ý xử lý.
2. Chỉ cho hội đồng:
   - **lý do** từng dòng (giải thích được);
   - **đường đứt** (luật JS tạm) và **đường liền** (AI thắng) trên biểu đồ;
   - từ khóa được tô đỏ.
3. Kết thúc → *Lừa đảo*.

## Phần 4 – Chống báo nhầm (1 phút)

Ở ô **Thử nhanh**, nhập: *"Ngân hàng không bao giờ yêu cầu chị cung cấp mã OTP qua điện thoại."* → **Thấp**.

Giải thích: có từ "OTP" nhưng đây là câu nhắc an toàn, nên nhóm *SAFE_ADVICE* trừ điểm. Muốn lên mức cao phải có ≥ 2 nhóm dấu hiệu hoặc 2 đoạn liên tiếp.

## Phần 5 – Khả năng chịu lỗi (1,5 phút)

1. Đang gọi bằng micro thì **tắt cửa sổ AI service**. Huy hiệu chuyển sang "luật từ khóa (dự phòng)" và trang vẫn chấm điểm.
2. **Bật lại** AI service. Sau ≤ 15 giây trang tự về "AI Python".
3. *(Nếu đã build C++)* Đổi tên file `audio_core*.pyd` rồi khởi động lại AI. `/health` báo `audio: librosa`, hệ thống vẫn chạy.

## Phần 6 – Dashboard và lịch sử (1,5 phút)

1. Vào **Tổng quan** (tab admin): xu hướng theo ngày, bấm sang 12 tuần, xem phân bố mức và kịch bản hay gặp.
2. Ở **Cảnh báo đang mở**, bấm *Báo nhầm* một cảnh báo. Tỉ lệ báo nhầm cập nhật: đây là phản hồi của con người để hiệu chỉnh hệ thống.
3. Vào **Lịch sử** → chi tiết cuộc gọi vừa demo. Chỉ ra lời thoại đã che số (`[SĐT]`, `[SỐ]`).
4. Chỉ nhanh **nhật ký kiểm toán** ở cuối trang Tổng quan.

## Phần 7 – Kết quả và hạn chế (1 phút)

Mở `data/eval_report.md` và nói thẳng:

- Dữ liệu train là tổng hợp; tập test khác nguồn nhưng nhỏ.
- Chỉ dùng luật: recall thấp, nhưng báo nhầm thấp.
- Mô hình cải thiện recall đến mức nào (điền số thật của bạn).
- Phát hiện giọng tổng hợp chỉ là heuristic.

## Câu hỏi hội đồng hay gặp – gợi ý trả lời

| Câu hỏi | Ý chính |
|---|---|
| Sao không dùng hẳn LLM? | Độ trễ, chi phí, quyền riêng tư (dữ liệu khách hàng). LLM chỉ là tầng tùy chọn, mặc định tắt, chỉ nhận văn bản đã che. |
| Kẻ gian né từ khóa thì sao? | Đó là lý do có mô hình học máy và cửa sổ ngữ cảnh 30 giây. Phần phân tích lỗi đã chỉ ra các trường hợp bỏ sót. |
| Kết quả có đáng tin không? | Nêu khoảng tin cậy, cách chia theo kịch bản, tập test khác nguồn và các hạn chế. |
| Có vi phạm quyền riêng tư không? | Thông báo ghi âm bắt buộc, che PII hai lớp, không lưu âm thanh, băm số điện thoại, nhật ký kiểm toán. |
| C++ để làm gì khi đã có Librosa? | Nhanh hơn (xem số đo), không phụ thuộc numba; có fallback nên không thành điểm lỗi đơn lẻ. |
