"""
setup_secrets.py – Sinh khóa bí mật dùng chung giữa PHP và Python.

Tạo 2 file (đều nằm trong .gitignore):
  web/includes/config.local.php   -> ai.shared_secret, security.phone_pepper
  ai_service/.env                 -> AI_SHARED_SECRET (giống hệt) + cấu hình mặc định

Chạy:  py scripts\\setup_secrets.py            (giữ nguyên nếu đã có)
       py scripts\\setup_secrets.py --force    (tạo khóa mới, ghi đè cả hai file)
"""
from __future__ import annotations

import argparse
import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PHP_LOCAL = ROOT / "web" / "includes" / "config.local.php"
ENV_FILE = ROOT / "ai_service" / ".env"
ENV_EXAMPLE = ROOT / "ai_service" / ".env.example"


def read_php_secret() -> str | None:
    if not PHP_LOCAL.is_file():
        return None
    m = re.search(r"'shared_secret'\s*=>\s*'([^']+)'", PHP_LOCAL.read_text(encoding="utf-8"))
    return m.group(1) if m else None


def read_env_secret() -> str | None:
    if not ENV_FILE.is_file():
        return None
    m = re.search(r"^AI_SHARED_SECRET=(.*)$", ENV_FILE.read_text(encoding="utf-8"), re.MULTILINE)
    return m.group(1).strip() if m and m.group(1).strip() else None


def write_php(secret: str, pepper: str) -> None:
    PHP_LOCAL.write_text(
        "<?php\n"
        "// Sinh tự động bởi scripts/setup_secrets.py – KHÔNG commit, KHÔNG chia sẻ file này.\n"
        "return [\n"
        f"    'ai' => ['shared_secret' => '{secret}'],\n"
        f"    'security' => ['phone_pepper' => '{pepper}'],\n"
        "];\n",
        encoding="utf-8",
    )


def write_env(secret: str) -> None:
    template = ENV_EXAMPLE.read_text(encoding="utf-8")
    content = re.sub(r"^AI_SHARED_SECRET=.*$", f"AI_SHARED_SECRET={secret}", template, flags=re.MULTILINE)
    ENV_FILE.write_text(content, encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="Sinh khóa bí mật cho VishGuard")
    ap.add_argument("--force", action="store_true", help="tạo khóa mới và ghi đè")
    args = ap.parse_args()

    php_secret, env_secret = read_php_secret(), read_env_secret()
    if not args.force and php_secret and env_secret:
        if php_secret == env_secret:
            print("Khóa đã có và KHỚP giữa PHP và Python – không thay đổi gì.")
            return 0
        print("CẢNH BÁO: khóa trong config.local.php và .env KHÁC NHAU -> token sẽ bị từ chối.")
        print("Chạy lại với --force để tạo khóa mới cho cả hai.")
        return 1

    # Giữ khóa đang có ở một phía (nếu có) để không làm hỏng phía còn lại
    secret = (None if args.force else (php_secret or env_secret)) or secrets.token_urlsafe(48)
    pepper = secrets.token_urlsafe(32)
    if args.force or not php_secret:
        write_php(secret, pepper)
        print(f"Đã ghi {PHP_LOCAL.relative_to(ROOT)}")
    if args.force or not env_secret:
        write_env(secret)
        print(f"Đã ghi {ENV_FILE.relative_to(ROOT)}")
    print("Xong. Khởi động lại AI service để nhận khóa mới.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
