"""
security.py – Xác thực token do PHP (web/api/token.php) cấp và che thông
tin cá nhân (PII) trong lời thoại.

Token là JWT HS256 tối giản, ký bằng AI_SHARED_SECRET dùng chung với PHP.
Tự cài đặt bằng thư viện chuẩn (hmac, hashlib) để dễ kiểm thử và không cần
thêm thư viện; luôn so sánh chữ ký bằng hmac.compare_digest (chống timing).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
import uuid


class AuthError(Exception):
    """Lỗi xác thực: code dùng trong JSON trả về, message tiếng Việt."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _b64url_decode(part: str) -> bytes:
    padding = "=" * (-len(part) % 4)
    return base64.urlsafe_b64decode(part + padding)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def encode_token(claims: dict, secret: str) -> str:
    """Tạo token giống hệt PHP (chỉ dùng cho kiểm thử/công cụ)."""
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64url_encode(json.dumps(claims, separators=(",", ":"), ensure_ascii=False).encode())
    sig = hmac.new(secret.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64url_encode(sig)}"


def verify_token(
    token: str | None,
    *,
    secret: str,
    required_scope: str,
    call_uuid: str | None = None,
    issuer: str = "vishing-web",
    leeway: int = 10,
    now: float | None = None,
) -> dict:
    """
    Kiểm tra chữ ký, hạn dùng, issuer, scope và call_uuid. Trả về claims.
    Ném AuthError nếu không hợp lệ.
    """
    if not secret or len(secret) < 32:
        raise AuthError("SERVER_MISCONFIGURED", "AI service chưa cấu hình AI_SHARED_SECRET (>= 32 ký tự)")
    if not token or not isinstance(token, str) or len(token) > 4096:
        raise AuthError("TOKEN_MISSING", "Thiếu token")
    parts = token.split(".")
    if len(parts) != 3:
        raise AuthError("TOKEN_INVALID", "Token sai định dạng")
    header_b64, payload_b64, sig_b64 = parts
    try:
        header = json.loads(_b64url_decode(header_b64))
        payload = json.loads(_b64url_decode(payload_b64))
        signature = _b64url_decode(sig_b64)
    except (ValueError, json.JSONDecodeError):
        raise AuthError("TOKEN_INVALID", "Token sai định dạng") from None

    # Chỉ chấp nhận HS256 (chặn tấn công đổi thuật toán "none")
    if not isinstance(header, dict) or header.get("alg") != "HS256":
        raise AuthError("TOKEN_INVALID", "Thuật toán token không được chấp nhận")
    expected = hmac.new(secret.encode(), f"{header_b64}.{payload_b64}".encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(expected, signature):
        raise AuthError("TOKEN_INVALID", "Chữ ký token không hợp lệ")
    if not isinstance(payload, dict):
        raise AuthError("TOKEN_INVALID", "Nội dung token không hợp lệ")

    t = time.time() if now is None else now
    exp = payload.get("exp")
    iat = payload.get("iat")
    if not isinstance(exp, (int, float)) or not isinstance(iat, (int, float)):
        raise AuthError("TOKEN_INVALID", "Token thiếu exp/iat")
    if t > exp + leeway:
        raise AuthError("TOKEN_EXPIRED", "Token đã hết hạn")
    if iat > t + leeway:
        raise AuthError("TOKEN_INVALID", "Token phát hành ở tương lai")
    if payload.get("iss") != issuer:
        raise AuthError("TOKEN_INVALID", "Issuer không hợp lệ")
    scopes = str(payload.get("scope", "")).split()
    if required_scope not in scopes:
        raise AuthError("TOKEN_SCOPE", f"Token không có quyền '{required_scope}'")
    if call_uuid is not None and str(payload.get("call", "")).lower() != call_uuid.lower():
        raise AuthError("TOKEN_CALL_MISMATCH", "Token không thuộc cuộc gọi này")
    return payload


def is_valid_uuid(value: str | None) -> bool:
    if not isinstance(value, str) or len(value) != 36:
        return False
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


# ---------------------------------------------------------------------------
# Che thông tin cá nhân – giống mask_pii() trong web/includes/helpers.php
# ---------------------------------------------------------------------------
_NB = r"(?<![^\W_])"   # ranh giới trái: trước đó không phải chữ/số
_NA = r"(?![^\W_])"    # ranh giới phải
_DIGIT_WORDS = "không|một|mốt|hai|ba|bốn|tư|năm|lăm|sáu|bảy|tám|chín"

_PII_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"), "[EMAIL]"),
    (re.compile(r"(?<!\d)(?:\d[ \-]?){12,18}\d(?!\d)"), "[SỐ_THẺ]"),
    (re.compile(r"(?<!\d)(?:\+?84|0)(?:[ .\-]?\d){8,10}(?!\d)"), "[SĐT]"),
    (re.compile(r"(?<!\d)\d{12}(?!\d)"), "[CCCD]"),
    (re.compile(r"(?<!\d)\d(?:[ .\-]?\d){3,}(?!\d)"), "[SỐ]"),
    (re.compile(_NB + rf"(?:(?:{_DIGIT_WORDS})\s+){{3,}}(?:{_DIGIT_WORDS})" + _NA, re.IGNORECASE), "[DÃY_SỐ]"),
]


def mask_pii(text: str | None) -> str:
    """Che email, số thẻ, SĐT, CCCD, dãy số dài (OTP/số tài khoản), dãy số đọc bằng chữ."""
    if not text:
        return ""
    for pattern, repl in _PII_RULES:
        text = pattern.sub(repl, text)
    return text
