"""
gen_seed.py – Sinh database/seed.sql: tài khoản demo, bộ luật scam_patterns
(đọc từ web/assets/data/scam_patterns.json) và ~110 cuộc gọi MẪU rải trong
12 tuần gần nhất để dashboard có biểu đồ ngay.

⚠ Đây là dữ liệu GIẢ để demo giao diện, KHÔNG dùng để đánh giá mô hình.
Thời gian được ghi dạng tương đối (NOW() - INTERVAL ...) nên import lúc nào
biểu đồ cũng có dữ liệu.

Chạy:  py scripts\\gen_seed.py          (chỉ cần Python chuẩn, không cần thư viện)
"""
from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATTERNS_FILE = ROOT / "web" / "assets" / "data" / "scam_patterns.json"
OUT_FILE = ROOT / "database" / "seed.sql"

# Mật khẩu demo: admin / Admin@123 ; nv01, nv02 / Agent@123 (sinh bằng password_hash của PHP).
# ĐỔI NGAY sau khi cài: php scripts\create_user.php --reset admin
HASH_ADMIN = "$2y$10$BRBVMh7EBiz0ZF6ukgUHaObNZkZM/kdX/8OgUVx6om9Ho/kp0LMyu"
HASH_AGENT = "$2y$10$PA4dT6H0e/Q1TKrClhEZSeHOMfs7M09ArYsSGSUDUgNoFBzzfKaim"

USERS = [
    (1, "admin", HASH_ADMIN, "Quản trị viên", "admin"),
    (2, "nv01", HASH_AGENT, "Nguyễn Văn An", "agent"),
    (3, "nv02", HASH_AGENT, "Trần Thị Bình", "agent"),
]

# Câu mẫu (đã che PII) kèm mã dấu hiệu tương ứng
SCAM_LINES = [
    ("Alo, tôi là cán bộ công an quận, anh đang liên quan đến vụ án rửa tiền.", ["IMPERSONATE_AUTHORITY", "THREAT"]),
    ("Anh phải giữ bí mật điều tra, không được nói với ai kể cả người nhà.", ["ISOLATION_SECRECY"]),
    ("Để chứng minh trong sạch anh chuyển tiền vào tài khoản tạm giữ của cơ quan.", ["MONEY_TRANSFER", "IMPERSONATE_AUTHORITY"]),
    ("Anh đọc mã OTP vừa gửi về điện thoại để xác minh ngay lập tức.", ["CREDENTIAL_OTP", "URGENCY"]),
    ("Em bên bộ phận chống gian lận, tài khoản của chị sắp bị phong tỏa tài khoản.", ["IMPERSONATE_BANK", "THREAT"]),
    ("Chị cài ứng dụng theo đường link em gửi để cập nhật sinh trắc học.", ["REMOTE_ACCESS"]),
    ("Tôi là giám đốc chi nhánh, em đổi số điện thoại nhận OTP cho khách này, bỏ qua xác minh.", ["IMPERSONATE_INTERNAL", "ACCOUNT_TAKEOVER"]),
    ("Chúc mừng anh trúng thưởng, anh nộp phí hồ sơ [SỐ] đồng để nhận quà.", ["LURE_REWARD", "MONEY_TRANSFER"]),
    ("Thẻ của chị được nâng hạn mức, chị đọc giúp em ba số mặt sau thẻ.", ["LURE_REWARD", "CREDENTIAL_PASSWORD"]),
    ("Con anh bị tai nạn đang cấp cứu, anh chuyển gấp tiền viện phí cho tôi.", ["FAMILY_EMERGENCY", "MONEY_TRANSFER"]),
]
LEGIT_LINES = [
    "Chào chị, em có thể hỗ trợ gì cho chị ạ?",
    "Chị cho em xin họ tên đầy đủ để kiểm tra thông tin.",
    "Thẻ của tôi bị nuốt ở cây ATM, tôi muốn được hỗ trợ.",
    "Ngân hàng không bao giờ yêu cầu chị cung cấp mã OTP qua điện thoại.",
    "Chị vui lòng đến phòng giao dịch gần nhất để làm lại thẻ.",
    "Tôi muốn hỏi lãi suất tiết kiệm kỳ hạn sáu tháng.",
    "Phí chuyển khoản liên ngân hàng hiện tại được miễn phí ạ.",
    "Cảm ơn chị đã gọi tới tổng đài, chúc chị một ngày tốt lành.",
]
FP_LINES = [
    ("Tôi không nhận được mã OTP khi chuyển khoản, nhờ em kiểm tra giúp.", ["CREDENTIAL_OTP", "MONEY_TRANSFER"]),
    ("Tôi quên mật khẩu đăng nhập ứng dụng, làm sao để đặt lại mật khẩu?", ["CREDENTIAL_PASSWORD", "ACCOUNT_TAKEOVER"]),
    ("Tôi muốn khóa tài khoản ngay vì vừa mất điện thoại.", ["THREAT"]),
]

PROFILE_MASKS = ["091****678", "098****321", "086****555", "070****909", "034****127", "088****246", "079****880", "056****013"]


def q(value) -> str:
    """Chuỗi SQL an toàn (escape dấu nháy và backslash)."""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return str(value)
    s = str(value).replace("\\", "\\\\").replace("'", "\\'")
    return f"'{s}'"


def at(minutes_ago: int, plus_seconds: int = 0) -> str:
    """Biểu thức thời gian tương đối."""
    expr = f"(NOW() - INTERVAL {minutes_ago} MINUTE)"
    return f"({expr} + INTERVAL {plus_seconds} SECOND)" if plus_seconds else expr


def level_of(score: int) -> str:
    return "high" if score >= 70 else "medium" if score >= 40 else "low"


def main() -> None:
    rnd = random.Random(42)
    data = json.loads(PATTERNS_FILE.read_text(encoding="utf-8"))
    patterns = data["patterns"]
    pattern_id = {p["code"]: i + 1 for i, p in enumerate(patterns)}
    pattern_name = {p["code"]: p["name"] for p in patterns}

    out: list[str] = []
    w = out.append
    w("-- =========================================================================")
    w("-- seed.sql – DỮ LIỆU MẪU (giả) cho VishGuard. Sinh tự động bởi scripts/gen_seed.py")
    w("-- Tài khoản demo: admin/Admin@123, nv01/Agent@123, nv02/Agent@123 -> ĐỔI MẬT KHẨU NGAY.")
    w("-- ⚠ Dữ liệu chỉ để demo dashboard, KHÔNG dùng để đánh giá mô hình.")
    w("-- =========================================================================")
    w("USE vishing_detector;")
    w("SET NAMES utf8mb4;")
    w("SET time_zone = '+07:00';")
    w("SET FOREIGN_KEY_CHECKS = 0;")
    for t in ["audit_logs", "alerts", "call_segments", "calls", "scam_patterns", "attacker_profiles", "users"]:
        w(f"TRUNCATE TABLE {t};")
    w("SET FOREIGN_KEY_CHECKS = 1;")
    w("")

    # Người dùng
    w("INSERT INTO users (id, username, password_hash, full_name, role) VALUES")
    w(",\n".join(f"  ({uid}, {q(u)}, {q(h)}, {q(n)}, {q(r)})" for uid, u, h, n, r in USERS) + ";")
    w("")

    # Bộ luật
    w("INSERT INTO scam_patterns (id, code, name, category, keywords, weight, description, advice) VALUES")
    rows = []
    for p in patterns:
        rows.append(
            f"  ({pattern_id[p['code']]}, {q(p['code'])}, {q(p['name'])}, {q(p['category'])}, "
            f"{q(json.dumps(p['keywords'], ensure_ascii=False))}, {int(p['weight'])}, "
            f"{q(p.get('description', ''))}, {q(p.get('advice', '') or None)})"
        )
    w(",\n".join(rows) + ";")
    w("")

    # Hồ sơ số gọi đến (hash ngẫu nhiên – không ứng với số thật nào)
    w("INSERT INTO attacker_profiles (id, phone_hash, phone_masked, total_calls, high_risk_calls, max_score, first_seen_at, last_seen_at) VALUES")
    prof_rows = []
    for i, mask in enumerate(PROFILE_MASKS, start=1):
        fake_hash = hashlib.sha256(f"demo-profile-{i}".encode()).hexdigest()
        prof_rows.append(f"  ({i}, {q(fake_hash)}, {q(mask)}, 0, 0, 0, NOW(), NOW())")
    w(",\n".join(prof_rows) + ";")
    w("")

    calls, segs, alerts, audits = [], [], [], []
    seg_id = 0
    alert_id = 0
    n_calls = 110
    for call_id in range(1, n_calls + 1):
        # Nhiều cuộc gọi hơn ở những ngày gần đây
        days_ago = int(abs(rnd.gauss(0, 30))) % 84
        minutes_ago = max(30, days_ago * 1440 + rnd.randint(0, 600))
        agent = rnd.choice([2, 3])
        r = rnd.random()
        kind = "scam" if r < 0.28 else "fp" if r < 0.38 else "legit"
        n_seg = rnd.randint(3, 8)
        seg_len = 4
        mode = "ai" if rnd.random() < 0.8 else "rules"
        synthetic = kind == "scam" and rnd.random() < 0.15
        profile = rnd.randint(1, len(PROFILE_MASKS)) if (kind == "scam" and rnd.random() < 0.7) or rnd.random() < 0.05 else None

        call_max, call_level = 0, "low"
        running = "low"
        seg_rows = []
        for k in range(n_seg):
            seg_id += 1
            if kind == "legit":
                text, codes = rnd.choice(LEGIT_LINES), []
                rule = rnd.randint(0, 12)
                text_s = rnd.randint(3, 25)
                final = min(35, max(rule, text_s) + rnd.randint(0, 6))
            elif kind == "fp":
                if k == 1:
                    text, codes = rnd.choice(FP_LINES)
                    rule = rnd.randint(35, 60)
                    text_s = rnd.randint(38, 58)
                    final = rnd.randint(40, 62)
                else:
                    text, codes = rnd.choice(LEGIT_LINES), []
                    rule, text_s = rnd.randint(0, 15), rnd.randint(5, 30)
                    final = min(39, max(rule, text_s))
            else:
                text, codes = rnd.choice(SCAM_LINES) if k > 0 else (rnd.choice(LEGIT_LINES[:2]), [])
                stage = min(k, 3)
                base = [rnd.randint(5, 30), rnd.randint(45, 66), rnd.randint(70, 85), rnd.randint(78, 96)][stage]
                rule = max(0, base - rnd.randint(0, 15))
                text_s = min(100, base + rnd.randint(-5, 6))
                final = base
            audio_s = rnd.randint(30, 70) if synthetic else rnd.randint(0, 25)
            level = level_of(final)
            if mode == "rules":
                text_s_val, audio_val = None, None
                final = rule
                level = level_of(final) if not (level_of(final) == "high" and len(codes) < 2) else "medium"
                if level == "medium" and final >= 70:
                    final = 69
            else:
                text_s_val, audio_val = text_s, audio_s
            reasons = [{"code": c, "source": "text" if mode == "ai" else "rules", "detail": pattern_name.get(c, c)} for c in codes]
            if synthetic and mode == "ai" and k >= 1:
                reasons.append({"code": "PROSODY_FLAT", "source": "audio", "detail": "Ngữ điệu đều bất thường"})
            start_ms = k * seg_len * 1000
            seg_rows.append((seg_id, call_id, k, start_ms, start_ms + seg_len * 1000, text,
                             "whisper" if mode == "ai" else "webspeech", rule, text_s_val, audio_val,
                             final, level, synthetic and k >= 1, reasons))
            if final > call_max:
                call_max = final
            # Cảnh báo khi mức tăng
            order = {"low": 0, "medium": 1, "high": 2}
            if level != "low" and order[level] > order[running]:
                alert_id += 1
                if kind == "scam":
                    status = rnd.choices(["confirmed", "open", "acknowledged"], [0.6, 0.25, 0.15])[0]
                elif kind == "fp":
                    status = rnd.choices(["false_positive", "open"], [0.7, 0.3])[0]
                else:
                    status = "open"
                pid = pattern_id.get(codes[0]) if codes else None
                msg = f"Rủi ro {'cao' if level == 'high' else 'trung bình'} tại 00:{k * seg_len:02d}" + (
                    f" – {pattern_name[codes[0]]}" if codes else "")
                handled = status != "open"
                alerts.append(
                    f"  ({alert_id}, {call_id}, {seg_id}, {q(pid)}, {q(level)}, {final}, {q(mode)}, {q(msg)}, {q(status)}, "
                    f"{agent if handled else 'NULL'}, {at(minutes_ago - 5) if handled else 'NULL'}, {at(minutes_ago, start_ms // 1000)})"
                )
                running = level
            if order[level] > order[call_level]:
                call_level = level

        duration = n_seg * seg_len + rnd.randint(0, 3)
        if kind == "scam":
            verdict = "scam" if rnd.random() < 0.7 else "unknown"
        elif kind == "fp":
            verdict = "legit"
        else:
            verdict = "legit" if rnd.random() < 0.4 else "unknown"
        uuid = "%08x-%04x-4%03x-%04x-%012x" % (
            rnd.getrandbits(32), rnd.getrandbits(16), rnd.getrandbits(12),
            0x8000 | rnd.getrandbits(14), rnd.getrandbits(48))
        source = rnd.choices(["mic", "file"], [0.7, 0.3])[0]
        calls.append(
            f"  ({call_id}, {q(uuid)}, {agent}, {q(profile)}, {q(source)}, {at(minutes_ago)}, {at(minutes_ago, duration)}, "
            f"{duration}, {call_max}, {q(call_level)}, {q(mode)}, {1 if synthetic else 0}, 1, {q(verdict)}, {at(minutes_ago)})"
        )
        for s in seg_rows:
            (sid, cid, seq, sms, ems, text, tsrc, rule, ts, aus, fin, lvl, syn, rs) = s
            segs.append(
                f"  ({sid}, {cid}, {seq}, {sms}, {ems}, {q(text)}, {q(tsrc)}, {rule}, {q(ts)}, {q(aus)}, {fin}, "
                f"{q(lvl)}, {1 if syn else 0}, {q(json.dumps(rs, ensure_ascii=False))}, {at(minutes_ago, sms // 1000)})"
            )
        audits.append(f"  ({agent}, 'call_ended', 'call', {call_id}, '127.0.0.1', 'seed', NULL, {at(minutes_ago, duration)})")

    w("INSERT INTO calls (id, call_uuid, agent_id, attacker_profile_id, source, started_at, ended_at, duration_sec, "
      "final_score, risk_level, analysis_mode, synthetic_suspected, consent_notified, agent_verdict, created_at) VALUES")
    w(",\n".join(calls) + ";")
    w("")
    for i in range(0, len(segs), 200):
        w("INSERT INTO call_segments (id, call_id, seq_no, start_ms, end_ms, transcript_masked, text_source, rule_score, "
          "text_score, audio_score, final_score, risk_level, is_synthetic_suspected, reasons, created_at) VALUES")
        w(",\n".join(segs[i:i + 200]) + ";")
        w("")
    if alerts:
        w("INSERT INTO alerts (id, call_id, segment_id, pattern_id, level, score, source, message, status, handled_by, handled_at, created_at) VALUES")
        w(",\n".join(alerts) + ";")
        w("")
    w("INSERT INTO audit_logs (user_id, action, target_type, target_id, ip_address, user_agent, details, created_at) VALUES")
    w(",\n".join(audits) + ";")
    w("")
    w("-- Tính lại thống kê hồ sơ số gọi đến từ bảng calls")
    w("UPDATE attacker_profiles ap JOIN (")
    w("  SELECT attacker_profile_id AS pid, COUNT(*) AS n, SUM(risk_level = 'high') AS h, MAX(final_score) AS m,")
    w("         MIN(started_at) AS f, MAX(started_at) AS l")
    w("  FROM calls WHERE attacker_profile_id IS NOT NULL GROUP BY attacker_profile_id")
    w(") x ON x.pid = ap.id")
    w("SET ap.total_calls = x.n, ap.high_risk_calls = x.h, ap.max_score = x.m, ap.first_seen_at = x.f, ap.last_seen_at = x.l;")
    w("")

    OUT_FILE.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"Đã ghi {OUT_FILE} ({n_calls} cuộc gọi, {len(segs)} đoạn, {len(alerts)} cảnh báo)")


if __name__ == "__main__":
    main()
