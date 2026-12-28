"""
analyze_transcript.py – Chấm điểm rủi ro vishing cho một đoạn lời thoại, chạy
bằng dòng lệnh (không cần web, MySQL hay token).

Chỉ GỌI LẠI các phần sẵn có của ai_service, không có cách chấm điểm riêng:
  mask_pii -> TextClassifier (PhoBERT -> TF-IDF -> luật từ khóa) -> fuse

Chạy (từ thư mục gốc dự án):
  ai_service\\.venv\\Scripts\\python.exe scripts\\analyze_transcript.py "Tôi là công an, anh đọc mã OTP"
  ai_service\\.venv\\Scripts\\python.exe scripts\\analyze_transcript.py --file loi_thoai.txt
  ai_service\\.venv\\Scripts\\python.exe scripts\\analyze_transcript.py --file loi_thoai.txt --json

- Với --file, MỖI DÒNG là một đoạn của cuộc gọi, theo đúng thứ tự nói. Mỗi đoạn được
  xét cùng các đoạn ngay trước nó, giống lúc giám sát trực tiếp.
- Chưa có mô hình thì chạy được bằng Python chuẩn (py -3), chỉ dùng luật từ khóa.
- Không ghi file, không gọi API ngoài, kể cả khi EXTERNAL_API_ENABLED=true.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ai_service"))

from config import settings  # noqa: E402
from fusion import CallState, fuse  # noqa: E402
from rules_engine import RuleEngine  # noqa: E402
from security import mask_pii  # noqa: E402
from text_classifier import TextClassifier  # noqa: E402

LEVEL_NAMES = {"low": "THẤP", "medium": "TRUNG BÌNH", "high": "CAO"}
MAX_REASONS = 8     # bằng số lý do main.py giữ lại cho mỗi đoạn
NOTE = "Điểm thấp KHÔNG có nghĩa là an toàn. Kết quả chỉ để hỗ trợ, quyết định cuối cùng thuộc về con người."
NOTE_RULES = ("Chưa có mô hình văn bản nên chỉ dùng luật từ khóa, bỏ sót nhiều kịch bản nói khác từ khóa. "
              "Chạy scripts/train_baseline.py để có mô hình.")


def read_text_file(path: Path) -> str:
    raw = path.read_bytes()
    # PowerShell 5.1 hay ghi file dạng UTF-16
    encoding = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    return raw.decode(encoding)


def merge_reasons(reasons: list[dict]) -> list[dict]:
    """Mỗi mã giữ lý do nặng nhất, sắp theo trọng số (giống analyze_core trong main.py)."""
    seen: dict[str, dict] = {}
    for r in reasons:
        code = r["code"]
        if code not in seen or abs(r["weight"]) > abs(seen[code]["weight"]):
            seen[code] = r
    return sorted(seen.values(), key=lambda r: -float(r["weight"]))[:MAX_REASONS]


def analyze(segments: list[str]) -> dict:
    rules = RuleEngine(settings.patterns_file)
    clf = TextClassifier(settings, rules)
    clf.load()
    state = CallState(call_uuid="cli", context_segments=settings.context_segments)
    out_segments, all_reasons = [], []
    for i, segment in enumerate(segments):
        text = mask_pii(segment)
        state.add_text(i, text)
        res = clf.analyze(state.context_text())
        fr = fuse(
            res.text_score, None, False, res.categories, state,
            medium=settings.threshold_medium, high=settings.threshold_high,
            min_categories_for_high=settings.min_categories_for_high,
            downgrade_after=settings.downgrade_after, seq_no=i,
        )
        reasons = merge_reasons(res.reasons + fr.reasons)
        all_reasons += reasons
        out_segments.append({"seq_no": i, "transcript": text, "score": fr.final_score, "level": fr.level,
                             "reasons": [r["code"] for r in reasons]})
    merged = merge_reasons(all_reasons)
    advice = []
    for r in merged:
        tip = rules.advice_for(r["code"])
        if tip and tip not in advice:
            advice.append(tip)
    return {
        "max_score": state.max_score,
        "max_level": state.max_level,
        "backend": clf.backend,
        "model_error": clf.error,
        "reasons": [{"code": r["code"], "weight": r["weight"], "detail": r["detail"]} for r in merged],
        "advice": advice,
        "segments": out_segments,
        "notes": [NOTE] + ([NOTE_RULES] if clf.backend == "rules" else []),
    }


def print_report(result: dict) -> None:
    print(f"Mức rủi ro cao nhất: {LEVEL_NAMES[result['max_level']]} ({result['max_score']}/100)")
    print(f"Bộ phân loại: {result['backend']}")
    if result["model_error"]:
        print(f"Lỗi mô hình: {result['model_error']}")
    print("\nDấu hiệu:")
    for r in result["reasons"]:
        print(f"  [{r['weight']:+g}] {r['detail']}")
    if not result["reasons"]:
        print("  (không khớp dấu hiệu nào)")
    if result["advice"]:
        print("\nGợi ý xử lý:")
        for tip in result["advice"]:
            print(f"  - {tip}")
    if len(result["segments"]) > 1:
        print("\nTheo từng đoạn:")
        for s in result["segments"]:
            print(f"  #{s['seq_no'] + 1:<3} {s['score']:>3}  {LEVEL_NAMES[s['level']]:<10}  {s['transcript']}")
    print()
    for note in result["notes"]:
        print(f"Lưu ý: {note}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Chấm điểm rủi ro vishing cho lời thoại tiếng Việt")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("text", nargs="?", help="lời thoại cần chấm, đặt trong dấu nháy")
    src.add_argument("--file", type=Path, help="file văn bản UTF-8, mỗi dòng là một đoạn của cuộc gọi")
    ap.add_argument("--json", action="store_true", help="in kết quả dạng JSON")
    args = ap.parse_args()

    if args.file:
        try:
            content = read_text_file(args.file)
        except (OSError, UnicodeDecodeError) as exc:
            ap.error(f"không đọc được {args.file}: {exc}")
    else:
        content = args.text
    segments = [line.strip() for line in content.splitlines() if line.strip()]
    if not segments:
        ap.error("lời thoại trống")

    result = analyze(segments)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_report(result)
    return 0


if __name__ == "__main__":
    # Lỗi nạp mô hình đã có trong kết quả (model_error), không cần in traceback
    logging.getLogger("vishing").setLevel(logging.CRITICAL)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")    # console Windows mặc định không in được tiếng Việt
    sys.exit(main())
