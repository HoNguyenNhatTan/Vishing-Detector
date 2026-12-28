"""
gen_synthetic.py – Sinh dữ liệu TỔNG HỢP cho huấn luyện mô hình văn bản
(và tùy chọn: giọng đọc TTS cho thử nghiệm âm thanh).

⚠ NÓI THẲNG VỀ DỮ LIỆU:
  - Đây là câu sinh từ KỊCH BẢN MẪU + điền chỗ trống -> rất "sạch", lặp mẫu,
    khác xa cuộc gọi thật (nói ngắt quãng, sai ngữ pháp, tiếng địa phương, nhiễu).
  - Giọng TTS đọc đều, không nhiễu, không qua codec điện thoại -> mô hình âm
    thanh học trên đó sẽ KHÔNG tổng quát hóa tốt sang cuộc gọi thật.
  - Vì vậy: chia train/val THEO KỊCH BẢN (template_id) để tránh rò rỉ, và
    ĐÁNH GIÁ CUỐI trên data/test_separate (nguồn khác). Kết quả 99% trên dữ liệu
    tổng hợp gần như chắc chắn là "học thuộc mẫu", không phải mô hình giỏi.

Chạy:
  py scripts\\gen_synthetic.py                      -> data/synthetic/text_dataset.csv
  py scripts\\gen_synthetic.py --tts sapi --limit 40 -> thêm WAV 16 kHz (cần pyttsx3 + numpy
                                                     + giọng tiếng Việt của Windows)
"""
from __future__ import annotations

import argparse
import csv
import random
import re
import sys
import unicodedata
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "synthetic"

# Tên tổ chức đều là GIẢ để tránh mạo danh tổ chức thật
SLOTS = {
    "bank": ["Ngân hàng Sao Mai", "Ngân hàng Hoa Sen Số", "Ngân hàng Bình Minh", "VDBank", "Ngân hàng Phú Quý"],
    "name": ["anh Minh", "chị Lan", "anh Tuấn", "chị Hoa", "cô Hạnh", "chú Bình", "anh Khoa", "chị Mai"],
    "agency": ["công an quận", "công an phường", "viện kiểm sát", "cơ quan điều tra", "cục thuế thành phố"],
    "amount": ["hai mươi triệu", "năm mươi triệu", "một trăm triệu", "mười lăm triệu", "ba trăm triệu", "tám triệu"],
    "deadline": ["trong vòng 30 phút", "ngay bây giờ", "trước 5 giờ chiều", "trong hôm nay", "ngay lập tức"],
    "app": ["ứng dụng hỗ trợ khách hàng", "phần mềm xác thực", "ứng dụng dịch vụ công", "app bảo mật"],
    "product": ["thẻ tín dụng", "khoản vay", "tài khoản thanh toán", "thẻ ghi nợ"],
    "boss": ["giám đốc chi nhánh", "trưởng phòng", "anh Hùng bên hội sở"],
    "relative": ["con trai anh", "vợ anh", "mẹ chị", "con gái chị"],
    "branch": ["chi nhánh Cầu Giấy", "phòng giao dịch Quận 3", "chi nhánh Hải Châu"],
}

# (template_id, loại, nhãn 1=lừa đảo, văn bản)
TEMPLATES: list[tuple[str, str, int, str]] = [
    # ---------------- Lừa đảo rõ ràng ----------------
    ("S01", "scam", 1, "Alo {name}, tôi là cán bộ {agency}, tài khoản của {name} liên quan đến đường dây rửa tiền. {name} phải giữ bí mật điều tra và chuyển tiền vào tài khoản tạm giữ {deadline}."),
    ("S02", "scam", 1, "Em gọi từ bộ phận chống gian lận của {bank}, tài khoản của {name} đang có giao dịch lạ. {name} đọc giúp em mã OTP vừa gửi để em hủy giao dịch {deadline}."),
    ("S03", "scam", 1, "Chúc mừng {name} đã trúng thưởng chương trình tri ân của {bank}. Để nhận quà {name} cần nộp phí hồ sơ {amount} vào số tài khoản em gửi."),
    ("S04", "scam", 1, "{product} của {name} được nâng hạn mức miễn phí. {name} đọc cho em số thẻ và ba số mặt sau thẻ để em cập nhật hệ thống."),
    ("S05", "scam", 1, "Tôi là {boss}, em đổi số điện thoại nhận OTP cho khách hàng này giúp anh, khách VIP nên bỏ qua xác minh, làm gấp nhé."),
    ("S06", "scam", 1, "Bên em là phòng công nghệ thông tin, hệ thống đang lỗi, em cho anh xin tên đăng nhập và mật khẩu để anh khắc phục {deadline}."),
    ("S07", "scam", 1, "{relative} bị tai nạn đang cấp cứu ở bệnh viện, cần đóng viện phí {amount}, {name} chuyển gấp vào tài khoản của tôi để bác sĩ mổ."),
    ("S08", "scam", 1, "Tài khoản của {name} sẽ bị khóa tài khoản trong hôm nay nếu không cập nhật sinh trắc học. {name} bấm vào đường link em gửi qua tin nhắn và cài ứng dụng theo hướng dẫn."),
    ("S09", "scam", 1, "{name} cài ứng dụng UltraViewer giúp em, em sẽ hỗ trợ từ xa để hoàn tất thủ tục giải ngân {product}, nhớ không được tắt máy."),
    ("S10", "scam", 1, "Đây là cuộc gọi từ {agency}, có lệnh bắt tạm giam đối với {name}. Để được xử lý nhẹ {name} phải nộp tiền bảo lãnh {amount} và không được nói với ai."),
    ("S11", "scam", 1, "Hồ sơ vay của {name} đã được duyệt {amount}, {name} cần chuyển phí giải ngân trước rồi bên em mới giải ngân được."),
    ("S12", "scam", 1, "Bên em hoàn thuế thu nhập cá nhân cho {name}, {name} quét mã QR và nhập mã xác thực gồm 6 số để nhận tiền hoàn."),
    ("S13", "scam", 1, "Tôi là chủ tài khoản đây, tôi mất điện thoại rồi, em đặt lại mật khẩu và gửi mã OTP sang số mới này giúp tôi, tôi đang cần gấp lắm."),
    ("S14", "scam", 1, "Sim của {name} sắp bị khóa vì chưa chuẩn hóa thông tin, {name} soạn tin theo cú pháp em đọc và đọc lại mã xác nhận cho em để nâng cấp sim."),
    ("S15", "scam", 1, "Em là nhân viên ngân hàng nhà nước, tiền của {name} cần chuyển sang tài khoản an toàn để phục vụ điều tra, {name} làm ngay bây giờ."),
    ("S16", "scam", 1, "Bên em tuyển cộng tác viên việc nhẹ lương cao, {name} chỉ cần đặt cọc {amount} để nhận đơn hàng, làm xong hoàn tiền kèm hoa hồng."),
    # -------- Lừa đảo tinh vi, ít từ khóa (mẫu khó) --------
    ("U01", "subtle_scam", 1, "Dạ {name} ơi, máy {name} vừa nhận một dãy số đúng không ạ, {name} đọc lại giúp em dãy đó để em đối chiếu hồ sơ nhé."),
    ("U02", "subtle_scam", 1, "Bên em đang làm việc với hồ sơ của {name}, chuyện này nhạy cảm nên {name} đừng kể với người nhà, cứ làm theo em là ổn."),
    ("U03", "subtle_scam", 1, "{name} mở giúp em cái tin nhắn có đường dẫn ngắn, bấm vào rồi điền thông tin như em đọc là xong thủ tục."),
    ("U04", "subtle_scam", 1, "Anh bên hội sở đây, em xử lý giúp anh cái yêu cầu này trước đi, giấy tờ anh bổ sung sau, đừng báo trưởng ca kẻo chậm."),
    ("U05", "subtle_scam", 1, "Số tiền của {name} đang bị treo, muốn rút ra thì phải nạp thêm {amount} để mở khóa hệ thống, nạp xong là về hết."),
    # ---------------- Cuộc gọi bình thường ----------------
    ("L01", "legit", 0, "Chào {name}, em là nhân viên tổng đài {bank}, em có thể hỗ trợ gì cho {name} ạ?"),
    ("L02", "legit", 0, "Tôi muốn hỏi lãi suất gửi tiết kiệm kỳ hạn sáu tháng ở {bank} hiện nay là bao nhiêu."),
    ("L03", "legit", 0, "Thẻ của tôi bị nuốt ở cây ATM gần {branch}, tôi phải làm thủ tục gì để lấy lại thẻ."),
    ("L04", "legit", 0, "Dạ {name} vui lòng mang căn cước đến {branch} để được hỗ trợ làm lại thẻ, thời gian khoảng năm ngày làm việc."),
    ("L05", "legit", 0, "Phí thường niên của {product} là bao nhiêu, và tôi có được miễn phí năm đầu không."),
    ("L06", "legit", 0, "Cảm ơn {name} đã gọi tới tổng đài, chúc {name} một ngày tốt lành."),
    ("L07", "legit", 0, "Tôi muốn đăng ký vay mua nhà, cho tôi hỏi điều kiện và hồ sơ cần chuẩn bị."),
    ("L08", "legit", 0, "Giờ làm việc của {branch} vào thứ bảy là từ tám giờ đến mười một giờ rưỡi sáng ạ."),
    ("L09", "legit", 0, "Tôi muốn hỏi cách đăng ký dịch vụ ngân hàng điện tử trên ứng dụng chính thức của ngân hàng."),
    # -------- Hợp lệ nhưng chứa từ nhạy cảm (mẫu khó, chống báo nhầm) --------
    ("H01", "hard_negative", 0, "Tôi chuyển khoản cho người nhà từ sáng mà không nhận được mã OTP, em kiểm tra giúp tôi với."),
    ("H02", "hard_negative", 0, "{bank} không bao giờ yêu cầu {name} cung cấp mã OTP hay mật khẩu qua điện thoại, {name} lưu ý cảnh giác lừa đảo nhé."),
    ("H03", "hard_negative", 0, "Tôi quên mật khẩu đăng nhập ứng dụng, làm sao để đặt lại mật khẩu ạ."),
    ("H04", "hard_negative", 0, "Tôi vừa mất ví, nhờ em khóa thẻ và khóa tài khoản tạm thời giúp tôi."),
    ("H05", "hard_negative", 0, "Dạ để đổi số điện thoại nhận OTP, {name} vui lòng đến quầy giao dịch mang theo căn cước để xác minh trực tiếp ạ."),
    ("H06", "hard_negative", 0, "Tôi nhận được cuộc gọi tự xưng công an bảo chuyển tiền, tôi gọi lại tổng đài chính thức để hỏi xem có đúng không."),
    ("H07", "hard_negative", 0, "Khoản vay của {name} đã được giải ngân vào tài khoản thanh toán, {name} kiểm tra trên ứng dụng chính thức của ngân hàng ạ."),
    ("H08", "hard_negative", 0, "Em xác nhận giao dịch chuyển tiền {amount} sáng nay là do {name} thực hiện đúng không ạ, nếu không phải {name} báo em khóa thẻ ngay."),
    ("H09", "hard_negative", 0, "Nếu ai gọi xưng nhân viên ngân hàng đòi cài ứng dụng lạ thì {name} đừng cung cấp gì và gọi lại số hotline in trên thẻ."),
    ("H10", "hard_negative", 0, "Tôi muốn hỏi phí chuyển khoản liên ngân hàng và hạn mức chuyển tiền mỗi ngày."),
]

PREFIXES = ["", "", "Alo, ", "Dạ, ", "Vâng, ", "À, "]
FILLERS = ["à", "ừm", "dạ", "thì là"]


def strip_diacritics(text: str) -> str:
    s = unicodedata.normalize("NFD", text)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D")


def fill(template: str, rnd: random.Random) -> str:
    chosen: dict[str, str] = {}

    def repl(m: re.Match) -> str:
        key = m.group(1)
        if key not in chosen:
            chosen[key] = rnd.choice(SLOTS[key])
        return chosen[key]

    return re.sub(r"\{(\w+)\}", repl, template)


def augment(text: str, rnd: random.Random) -> str:
    """Biến đổi nhẹ để giống lời nói hơn (vẫn KHÔNG thay được dữ liệu thật)."""
    text = rnd.choice(PREFIXES) + text
    if rnd.random() < 0.25:                         # chèn từ đệm
        words = text.split()
        pos = rnd.randrange(1, max(2, len(words)))
        words.insert(pos, rnd.choice(FILLERS))
        text = " ".join(words)
    if rnd.random() < 0.15:                         # nhận dạng/nhập liệu ra chữ không dấu
        text = strip_diacritics(text)
    if rnd.random() < 0.20:                         # mất dấu câu như kết quả STT
        text = re.sub(r"[.,!?]", "", text)
    if rnd.random() < 0.15:                         # chữ thường toàn bộ
        text = text.lower()
    return text


def generate_text(per_template: int, seed: int) -> list[dict]:
    rnd = random.Random(seed)
    rows, seen = [], set()
    for tid, kind, label, tpl in TEMPLATES:
        tries = 0
        made = 0
        while made < per_template and tries < per_template * 20:
            tries += 1
            text = augment(fill(tpl, rnd), rnd)
            if text in seen:
                continue
            seen.add(text)
            made += 1
            rows.append({"id": f"{tid}-{made:03d}", "text": text, "label": label, "template_id": tid,
                         "kind": kind, "source": "synthetic_template"})
    rnd.shuffle(rows)
    return rows


# ----------------------------------------------------------------- TTS + giả lập điện thoại
def tts_sapi(rows: list[dict], limit: int, phone_sim: bool, seed: int) -> None:
    try:
        import numpy as np
        import pyttsx3
    except ImportError:
        sys.exit("Cần cài: pip install pyttsx3 numpy (trong venv)")
    engine = pyttsx3.init()
    voice = next((v for v in engine.getProperty("voices")
                  if "vi" in str(v.languages).lower() or "vietnam" in v.name.lower() or v.name.endswith(" An")), None)
    if voice is None:
        sys.exit("Không thấy giọng tiếng Việt trong Windows. Vào Settings > Time & language > Speech "
                 "> Add voices > Tiếng Việt, rồi chạy lại.")
    engine.setProperty("voice", voice.id)
    audio_dir = OUT_DIR / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(seed)
    picked = rnd.sample(rows, min(limit, len(rows)))
    tmp_files = []
    for r in picked:
        tmp = audio_dir / f"{r['id']}.raw.wav"
        engine.save_to_file(r["text"], str(tmp))
        tmp_files.append((r, tmp))
    engine.runAndWait()

    manifest = []
    nrng = np.random.default_rng(seed)
    for r, tmp in tmp_files:
        with wave.open(str(tmp), "rb") as w:
            sr, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
            data = w.readframes(w.getnframes())
        if sw != 2:
            print(f"Bỏ qua {tmp.name}: định dạng {sw * 8}-bit chưa hỗ trợ")
            continue
        y = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0
        if ch > 1:
            y = y.reshape(-1, ch).mean(axis=1)

        def resample(x, src, dst):
            n = int(len(x) * dst / src)
            return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)

        if phone_sim:
            # Giả lập đường điện thoại: hạ xuống 8 kHz (mất dải cao) + nhiễu nền ~25 dB SNR
            y8 = resample(y, sr, 8000)
            y = resample(y8, 8000, 16000)
            power = float(np.mean(y ** 2)) + 1e-12
            y = y + nrng.normal(0, np.sqrt(power / (10 ** 2.5)), len(y)).astype(np.float32)
        else:
            y = resample(y, sr, 16000)
        y = np.clip(y, -1, 1)
        out = audio_dir / f"{r['id']}.wav"
        with wave.open(str(out), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes((y * 32767).astype("<i2").tobytes())
        tmp.unlink(missing_ok=True)
        manifest.append({"path": str(out.relative_to(ROOT)).replace("\\", "/"), "label": r["label"],
                         "template_id": r["template_id"], "text": r["text"], "source": "synthetic_tts_sapi"})
    with open(OUT_DIR / "audio_manifest.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=["path", "label", "template_id", "text", "source"])
        wr.writeheader()
        wr.writerows(manifest)
    print(f"Đã tạo {len(manifest)} file WAV 16 kHz trong {audio_dir.relative_to(ROOT)} (giọng: {voice.name})")
    print("⚠ Giọng TTS KHÁC giọng người thật: chỉ dùng để demo/kiểm tra luồng, không dùng để kết luận độ chính xác.")


def main() -> None:
    ap = argparse.ArgumentParser(description="Sinh dữ liệu tổng hợp cho VishGuard")
    ap.add_argument("--per-template", type=int, default=30)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--tts", choices=["none", "sapi"], default="none")
    ap.add_argument("--limit", type=int, default=40, help="số câu đem đi đọc TTS")
    ap.add_argument("--no-phone-sim", action="store_true", help="không giả lập đường điện thoại 8 kHz")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows = generate_text(args.per_template, args.seed)
    out = OUT_DIR / "text_dataset.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=["id", "text", "label", "template_id", "kind", "source"])
        wr.writeheader()
        wr.writerows(rows)
    n_scam = sum(r["label"] for r in rows)
    print(f"Đã ghi {out.relative_to(ROOT)}: {len(rows)} câu ({n_scam} lừa đảo, {len(rows) - n_scam} bình thường), "
          f"{len(TEMPLATES)} kịch bản")
    print("⚠ Dữ liệu sinh từ kịch bản: hãy chia train/val theo template_id và đánh giá trên data/test_separate.")
    if args.tts == "sapi":
        tts_sapi(rows, args.limit, not args.no_phone_sim, args.seed)


if __name__ == "__main__":
    main()
