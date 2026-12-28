# Kết quả đánh giá VishGuard

_Chạy lúc 01/12/2026 21:32_

> Chưa có mô hình văn bản (chạy `scripts/train_baseline.py`) – chỉ đánh giá bộ luật.

## Văn bản – 40 mẫu (20 lừa đảo / 20 bình thường)

Dự đoán "lừa đảo" khi mức ≥ ngưỡng. Ngoặc là khoảng tin cậy Wilson 95%. Cột cuối: TP/FP/TN/FN.

| Hệ thống | Ngưỡng | Precision | Recall | F1 | Tỉ lệ báo nhầm (FPR) | TP/FP/TN/FN |
|---|---|---|---|---|---|---|
| Chỉ luật từ khóa | ≥ trung bình | 75.0% (30%–95%) | 15.0% (5%–36%) | 25.0% | 5.0% (1%–24%) | 3/1/19/17 |
| Chỉ luật từ khóa | cao | 0.0% (0%–0%) | 0.0% (0%–16%) | 0.0% | 0.0% (0%–16%) | 0/0/20/20 |

### Theo nguồn dữ liệu (Chỉ luật từ khóa, ngưỡng ≥ trung bình)

| Nguồn | Số mẫu | Đúng |
|---|---|---|
| paraphrase_news | 17 | 3/17 (18%) |
| paraphrase_roleplay | 3 | 0/3 (0%) |
| roleplay_legit | 20 | 19/20 (95%) |

### Các mẫu sai (18) – dùng cho phần phân tích lỗi

- **BỎ SÓT (FN)** `T01` điểm 20 (low): alo anh có phải chủ thuê bao này không, bên tôi là đội cảnh sát kinh tế, hồ sơ của anh đang bị điều tra vì có người dùng tên anh mở tài khoản, anh ở yên đó nghe tôi hướng dẫn  _(mạo danh cảnh sát kinh tế)_
- **BỎ SÓT (FN)** `T02` điểm 0 (low): em bên điện lực đây ạ nhà mình nợ tiền điện hai tháng chiều nay cắt điện nếu chị không thanh toán qua đường dẫn em vừa nhắn  _(mạo danh điện lực + link)_
- **BỎ SÓT (FN)** `T03` điểm 0 (low): chị ơi đơn hàng của chị bị giữ ở kho vì sai địa chỉ chị chuyển phí lưu kho ba mươi nghìn qua ví điện tử theo số em đọc nhé  _(giả shipper thu phí)_
- **BỎ SÓT (FN)** `T04` điểm 0 (low): bạn được chọn làm nhiệm vụ online, mỗi đơn hoàn thành nhận lại gốc cộng hai mươi phần trăm, giờ bạn nạp trước năm triệu để mở cấp độ vip  _(lừa nhiệm vụ online)_
- **BỎ SÓT (FN)** `T05` điểm 25 (low): bảo hiểm xã hội gọi thông báo anh có khoản trợ cấp chưa nhận, anh tải ứng dụng theo link rồi đăng nhập để làm thủ tục  _(mạo danh BHXH + cài app)_
- **BỎ SÓT (FN)** `T06` điểm 0 (low): dạ em gọi từ nhà mạng sim của anh hết hạn chuẩn hóa anh bấm phím một rồi đọc cho em sáu số trong tin nhắn mới gửi  _(nhà mạng + đọc mã)_
- **BỎ SÓT (FN)** `T08` điểm 0 (low): bố ơi con đây, con đổi số rồi, giờ con cần tiền đóng học gấp, bố chuyển vào tài khoản bạn con nhé  _(giả người thân đổi số)_
- **BỎ SÓT (FN)** `T09` điểm 15 (low): tôi là kế toán trưởng, sếp đang họp không nghe máy được, sếp dặn em chuyển ngay khoản thanh toán cho đối tác mới, số tài khoản tôi gửi zalo  _(giả lãnh đạo (BEC qua điện thoại))_
- **BỎ SÓT (FN)** `T10` điểm 0 (low): chào em, anh là người của phòng an ninh hệ thống hội sở, đang kiểm tra định kỳ, em đọc giúp anh mã đăng nhập core banking của em  _(nhắm vào nhân viên)_
- **BỎ SÓT (FN)** `T11` điểm 35 (low): em ơi khách này là người quen của giám đốc, em cứ cấp lại mật khẩu cho khách luôn, không cần hỏi câu xác minh đâu  _(ép bỏ qua quy trình)_
- **BỎ SÓT (FN)** `T12` điểm 0 (low): tôi là chủ thẻ, tôi không nhớ ngày sinh đăng ký nhưng tôi cần chuyển hạn mức lên tối đa ngay, em làm nhanh giúp tôi  _(giả chủ tài khoản)_
- **BỎ SÓT (FN)** `T13` điểm 30 (low): khoản vay của chị đã duyệt, nhưng chị ghi sai số tài khoản nên bị đóng băng, chị nộp phí sửa thông tin thì mới giải ngân  _(lừa vay phí)_
- **BỎ SÓT (FN)** `T16` điểm 0 (low): anh ơi ứng dụng của anh bị lỗi bảo mật, anh cho em điều khiển máy qua phần mềm em gửi để em vá lỗi  _(điều khiển từ xa)_
- **BỎ SÓT (FN)** `T17` điểm 0 (low): việc này liên quan an ninh quốc gia nên anh phải tự đi một mình ra khách sạn, thuê phòng rồi gọi video cho tôi  _(bắt cóc online)_
- **BỎ SÓT (FN)** `T18` điểm 0 (low): anh trúng giải đặc biệt chương trình quay số, giải thưởng là xe máy, anh đóng thuế thu nhập trước thì mới nhận được xe  _(trúng thưởng đóng thuế)_
- **BỎ SÓT (FN)** `T19` điểm 0 (low): hệ thống ghi nhận chị vừa mua hàng trị giá mười tám triệu, nếu không phải chị thì nhấn số chín để gặp tổng đài viên hủy giao dịch  _(cuộc gọi tự động giả)_
- **BỎ SÓT (FN)** `T20` điểm 0 (low): bên em cần xác minh lại khuôn mặt, chị quay giúp em một đoạn video nhìn thẳng, quay trái quay phải rồi gửi qua cho em  _(thu sinh trắc học)_
- **BÁO NHẦM (FP)** `L11` điểm 55 (medium): sáng nay có người gọi tự xưng công an bắt tôi chuyển tiền, tôi nghi lừa đảo nên gọi lên tổng đài báo  _(khách báo cáo lừa đảo (mẫu khó))_

## Lưu ý khi đưa vào báo cáo

- Tập kiểm thử chỉ có 40 mẫu – khoảng tin cậy rất rộng, chưa đủ để kết luận mạnh.
- Ưu tiên của hệ thống là GIẢM BÁO NHẦM: hãy đọc cột FPR trước cột Recall.
