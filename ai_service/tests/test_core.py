"""
test_core.py – Kiểm thử các phần lõi KHÔNG cần thư viện ngoài:
token (security), che PII, bộ luật (rules_engine), fusion.

Chạy (từ thư mục gốc dự án):
  py -m unittest discover -s ai_service/tests -v
"""
from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

AI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_DIR))

from fusion import CallState, fuse  # noqa: E402
from rules_engine import RuleEngine  # noqa: E402
from security import AuthError, encode_token, mask_pii, verify_token  # noqa: E402

PATTERNS = AI_DIR.parent / "web" / "assets" / "data" / "scam_patterns.json"
SECRET = "x" * 48
CALL = "8f1c2e7a-1234-4abc-9def-0123456789ab"


def claims(**over):
    now = int(time.time())
    c = {"iss": "vishing-web", "sub": "2", "role": "agent", "call": CALL,
         "scope": "analyze stream", "iat": now, "exp": now + 300, "jti": "abc"}
    c.update(over)
    return c


class TokenTests(unittest.TestCase):
    def test_valid(self):
        tok = encode_token(claims(), SECRET)
        self.assertEqual(verify_token(tok, secret=SECRET, required_scope="analyze", call_uuid=CALL)["sub"], "2")

    def test_tampered_signature(self):
        tok = encode_token(claims(), SECRET)
        bad = tok[:-2] + ("AA" if not tok.endswith("AA") else "BB")
        with self.assertRaises(AuthError):
            verify_token(bad, secret=SECRET, required_scope="analyze")

    def test_wrong_secret(self):
        tok = encode_token(claims(), "y" * 48)
        with self.assertRaises(AuthError):
            verify_token(tok, secret=SECRET, required_scope="analyze")

    def test_expired(self):
        tok = encode_token(claims(exp=int(time.time()) - 100), SECRET)
        with self.assertRaises(AuthError) as cm:
            verify_token(tok, secret=SECRET, required_scope="analyze")
        self.assertEqual(cm.exception.code, "TOKEN_EXPIRED")

    def test_scope_and_call(self):
        tok = encode_token(claims(scope="analyze"), SECRET)
        with self.assertRaises(AuthError):
            verify_token(tok, secret=SECRET, required_scope="stream")
        tok = encode_token(claims(), SECRET)
        with self.assertRaises(AuthError):
            verify_token(tok, secret=SECRET, required_scope="analyze", call_uuid="00000000-0000-4000-8000-000000000000")

    def test_alg_none_rejected(self):
        import base64
        import json
        h = base64.urlsafe_b64encode(json.dumps({"alg": "none"}).encode()).rstrip(b"=").decode()
        p = base64.urlsafe_b64encode(json.dumps(claims()).encode()).rstrip(b"=").decode()
        with self.assertRaises(AuthError):
            verify_token(f"{h}.{p}.", secret=SECRET, required_scope="analyze")

    def test_short_secret_refused(self):
        with self.assertRaises(AuthError):
            verify_token("a.b.c", secret="short", required_scope="analyze")


class PiiTests(unittest.TestCase):
    def test_mask(self):
        t = ("Số của tôi 0912 345 678, thẻ 4111 1111 1111 1111, mã OTP 123456, CCCD 001234567890, "
             "email an.nguyen@example.com, mã là một hai ba bốn năm sáu")
        m = mask_pii(t)
        for secret in ["0912 345 678", "4111", "123456", "001234567890", "an.nguyen@example.com", "một hai ba bốn"]:
            self.assertNotIn(secret, m)
        for token in ["[SĐT]", "[SỐ_THẺ]", "[SỐ]", "[CCCD]", "[EMAIL]", "[DÃY_SỐ]"]:
            self.assertIn(token, m)

    def test_keeps_short_numbers(self):
        self.assertEqual(mask_pii("trong vòng 30 phút, mã gồm 6 số"), "trong vòng 30 phút, mã gồm 6 số")


class RuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = RuleEngine(PATTERNS)

    def test_high_scam(self):
        r = self.rules.analyze("Tôi là cán bộ công an, anh đọc mã OTP vừa gửi cho tôi ngay lập tức")
        self.assertEqual(r.level, "high")
        self.assertGreaterEqual(r.score, 70)
        self.assertIn("credential", r.categories)

    def test_medium(self):
        r = self.rules.analyze("tôi là công an, anh đọc mã OTP cho tôi")
        self.assertEqual(r.level, "medium")
        self.assertEqual(r.score, 65)

    def test_unaccented(self):
        r = self.rules.analyze("toi la can bo cong an, anh doc ma otp ngay lap tuc")
        self.assertEqual(r.level, "high")

    def test_safe_advice_reduces(self):
        r = self.rules.analyze("Ngân hàng không bao giờ yêu cầu chị cung cấp mã OTP qua điện thoại")
        self.assertEqual(r.level, "low")

    def test_legit(self):
        r = self.rules.analyze("Tôi muốn hỏi lãi suất tiết kiệm kỳ hạn sáu tháng")
        self.assertEqual(r.score, 0)

    def test_no_false_match_gap(self):
        # "gặp" (gặp mặt) không được khớp với "gấp" khi văn bản có dấu
        r = self.rules.analyze("Hẹn gặp chị ở phòng giao dịch")
        self.assertNotIn("URGENCY", [x["code"] for x in r.reasons])


class FusionTests(unittest.TestCase):
    def test_high_needs_confirmation(self):
        st = CallState(call_uuid=CALL)
        r1 = fuse(85, None, False, ["credential"], st, seq_no=0)
        self.assertEqual(r1.level, "medium")
        self.assertEqual(r1.final_score, 69)
        r2 = fuse(80, None, False, ["credential"], st, seq_no=1)
        self.assertEqual(r2.level, "high")

    def test_two_categories_go_high_immediately(self):
        st = CallState(call_uuid=CALL)
        r = fuse(85, None, False, ["credential", "impersonation"], st, seq_no=0)
        self.assertEqual(r.level, "high")

    def test_audio_does_not_dilute_text(self):
        st = CallState(call_uuid=CALL)
        r = fuse(90, 0, False, ["credential", "impersonation"], st, seq_no=0)
        self.assertEqual(r.final_score, 90)

    def test_audio_only_capped_medium(self):
        st = CallState(call_uuid=CALL)
        r = fuse(None, 100, True, [], st, seq_no=0)
        self.assertEqual(r.level, "medium")
        r = fuse(10, 100, True, [], st, seq_no=1)
        self.assertNotEqual(r.level, "high")

    def test_hysteresis(self):
        st = CallState(call_uuid=CALL)
        fuse(85, None, False, ["credential", "impersonation"], st, seq_no=0)
        levels = [fuse(5, None, False, [], st, seq_no=i).level for i in range(1, 4)]
        self.assertEqual(levels, ["high", "high", "medium"])


if __name__ == "__main__":
    unittest.main()
