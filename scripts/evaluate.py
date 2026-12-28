"""
evaluate.py – Đánh giá precision / recall / F1 / tỉ lệ báo nhầm (FPR) trên tập
kiểm thử KHÁC NGUỒN (data/test_separate), so sánh các hệ thống:
  - "rules"   : chỉ bộ luật từ khóa (chế độ dự phòng khi Python sập dùng cùng luật)
  - "model"   : mô hình văn bản đang có (baseline TF-IDF hoặc PhoBERT) trộn với luật
  - (tùy chọn) "end-to-end audio": WAV -> Whisper -> văn bản + âm thanh -> fusion

Chạy (venv của ai_service):
  ai_service\\.venv\\Scripts\\python.exe scripts\\evaluate.py
  ai_service\\.venv\\Scripts\\python.exe scripts\\evaluate.py --audio data\\test_separate\\audio_manifest.csv

Kết quả in ra màn hình và ghi data/eval_report.md (dán vào báo cáo).
Có khoảng tin cậy Wilson 95% vì tập kiểm thử nhỏ.
"""
from __future__ import annotations

import argparse
import csv
import math
import sys
import time
import wave
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ai_service"))

from config import settings  # noqa: E402
from fusion import CallState, fuse  # noqa: E402
from rules_engine import RuleEngine  # noqa: E402

TEST_TEXT = ROOT / "data" / "test_separate" / "test_text.csv"
REPORT = ROOT / "data" / "eval_report.md"


# ------------------------------------------------------------------ chỉ số
def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def metrics(y: list[int], pred: list[int]) -> dict:
    tp = sum(1 for a, b in zip(y, pred) if a == 1 and b == 1)
    fp = sum(1 for a, b in zip(y, pred) if a == 0 and b == 1)
    tn = sum(1 for a, b in zip(y, pred) if a == 0 and b == 0)
    fn = sum(1 for a, b in zip(y, pred) if a == 1 and b == 0)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    fpr = fp / (fp + tn) if fp + tn else 0.0
    return {"tp": tp, "fp": fp, "tn": tn, "fn": fn, "precision": precision, "recall": recall, "f1": f1,
            "fpr": fpr, "accuracy": (tp + tn) / max(1, len(y)),
            "precision_ci": wilson(tp, tp + fp), "recall_ci": wilson(tp, tp + fn), "fpr_ci": wilson(fp, fp + tn)}


def fmt_row(name: str, thr: str, m: dict) -> str:
    pc, rc, fc = m["precision_ci"], m["recall_ci"], m["fpr_ci"]
    return (f"| {name} | {thr} | {m['precision']:.1%} ({pc[0]:.0%}–{pc[1]:.0%}) | {m['recall']:.1%} ({rc[0]:.0%}–{rc[1]:.0%}) "
            f"| {m['f1']:.1%} | {m['fpr']:.1%} ({fc[0]:.0%}–{fc[1]:.0%}) | {m['tp']}/{m['fp']}/{m['tn']}/{m['fn']} |")


def level_rank(level: str) -> int:
    return {"low": 0, "medium": 1, "high": 2}[level]


# ------------------------------------------------------------- đánh giá chữ
def eval_text(lines: list[str]) -> tuple[dict, list]:
    with open(TEST_TEXT, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    y = [int(r["label"]) for r in rows]
    rules = RuleEngine(settings.patterns_file)

    systems: dict[str, list[tuple[int, str]]] = {}   # tên -> [(điểm, mức sau fusion)]
    preds_rules = []
    for r in rows:
        res = rules.analyze(r["text"])
        preds_rules.append((res.score, res.level))
    systems["Chỉ luật từ khóa"] = preds_rules

    backend = "rules"
    try:
        from text_classifier import TextClassifier
        clf = TextClassifier(settings, rules)
        clf.load()
        backend = clf.backend
        if backend != "rules":
            preds = []
            for r in rows:
                tr = clf.analyze(r["text"])
                fr = fuse(tr.text_score, None, False, tr.categories, CallState(call_uuid="eval"),
                          medium=settings.threshold_medium, high=settings.threshold_high,
                          min_categories_for_high=settings.min_categories_for_high)
                preds.append((fr.final_score, fr.level))
            systems[f"Mô hình ({backend}) + luật + fusion"] = preds
    except Exception as exc:  # noqa: BLE001
        lines.append(f"> Không nạp được mô hình văn bản: {exc}\n")

    if backend == "rules":
        lines.append("> Chưa có mô hình văn bản (chạy `scripts/train_baseline.py`) – chỉ đánh giá bộ luật.\n")

    lines.append(f"## Văn bản – {len(rows)} mẫu ({sum(y)} lừa đảo / {len(y) - sum(y)} bình thường)\n")
    lines.append("Dự đoán \"lừa đảo\" khi mức ≥ ngưỡng. Ngoặc là khoảng tin cậy Wilson 95%. "
                 "Cột cuối: TP/FP/TN/FN.\n")
    lines.append("| Hệ thống | Ngưỡng | Precision | Recall | F1 | Tỉ lệ báo nhầm (FPR) | TP/FP/TN/FN |")
    lines.append("|---|---|---|---|---|---|---|")
    results = {}
    for name, preds in systems.items():
        for thr_name, min_rank in (("≥ trung bình", 1), ("cao", 2)):
            p = [1 if level_rank(lv) >= min_rank else 0 for _, lv in preds]
            m = metrics(y, p)
            results[(name, thr_name)] = m
            lines.append(fmt_row(name, thr_name, m))
    lines.append("")

    # Theo nguồn + liệt kê lỗi của hệ thống tốt nhất
    best = list(systems.keys())[-1]
    bp = [1 if level_rank(lv) >= 1 else 0 for _, lv in systems[best]]
    lines.append(f"### Theo nguồn dữ liệu ({best}, ngưỡng ≥ trung bình)\n")
    lines.append("| Nguồn | Số mẫu | Đúng |")
    lines.append("|---|---|---|")
    for src in sorted({r["source"] for r in rows}):
        idx = [i for i, r in enumerate(rows) if r["source"] == src]
        ok = sum(1 for i in idx if bp[i] == y[i])
        lines.append(f"| {src} | {len(idx)} | {ok}/{len(idx)} ({ok / len(idx):.0%}) |")
    lines.append("")
    errors = [(rows[i], systems[best][i]) for i in range(len(rows)) if bp[i] != y[i]]
    lines.append(f"### Các mẫu sai ({len(errors)}) – dùng cho phần phân tích lỗi\n")
    for r, (score, lv) in errors:
        kind = "BÁO NHẦM (FP)" if r["label"] == "0" else "BỎ SÓT (FN)"
        lines.append(f"- **{kind}** `{r['id']}` điểm {score} ({lv}): {r['text']}  _({r['note']})_")
    lines.append("")
    return results, rows


# ------------------------------------------------------ đánh giá đầu-cuối audio
def read_wav_16k(path: Path):
    import numpy as np
    with wave.open(str(path), "rb") as w:
        sr, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
        data = w.readframes(w.getnframes())
    if sw != 2:
        raise ValueError("chỉ hỗ trợ WAV 16-bit")
    y = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        y = y.reshape(-1, ch).mean(axis=1)
    if sr != 16000:
        n = int(len(y) * 16000 / sr)
        y = np.interp(np.linspace(0, len(y) - 1, n), np.arange(len(y)), y).astype(np.float32)
    return y


def eval_audio(manifest: Path, lines: list[str]) -> None:
    from audio_features import AudioAnalyzer
    from security import mask_pii
    from stt import SpeechToText
    from text_classifier import TextClassifier

    rules = RuleEngine(settings.patterns_file)
    audio = AudioAnalyzer(settings)
    stt = SpeechToText(settings)
    stt.load()
    clf = TextClassifier(settings, rules)
    clf.load()
    with open(manifest, encoding="utf-8") as f:
        items = list(csv.DictReader(f))
    y, pred, synth, rtf = [], [], 0, []
    seg = int(settings.segment_seconds * 16000)
    for it in items:
        path = (ROOT / it["path"]) if not Path(it["path"]).is_absolute() else Path(it["path"])
        sig = read_wav_16k(path)
        state = CallState(call_uuid=it["path"], context_segments=settings.context_segments)
        t0 = time.perf_counter()
        for k, start in enumerate(range(0, len(sig), seg)):
            chunk = sig[start:start + seg]
            if len(chunk) < 16000:
                break
            ar = audio.analyze(chunk, 16000)
            text = mask_pii(stt.transcribe(chunk) or "") if ar.speech_ratio >= 0.1 else ""
            tr = None
            if text:
                state.add_text(k, text)
                tr = clf.analyze(state.context_text())
            fuse(tr.text_score if tr else None, ar.audio_score if ar.evaluated else None, ar.is_synthetic_suspected,
                 tr.categories if tr else [], state, medium=settings.threshold_medium, high=settings.threshold_high,
                 seq_no=k)
            synth += int(ar.is_synthetic_suspected)
        rtf.append((time.perf_counter() - t0) / max(0.1, len(sig) / 16000))
        y.append(int(it["label"]))
        pred.append(1 if level_rank(state.max_level) >= 1 else 0)
    m = metrics(y, pred)
    lines.append(f"## Đầu-cuối từ âm thanh – {len(items)} file ({manifest.name})\n")
    lines.append(f"STT: {stt.name} · văn bản: {clf.backend} · âm thanh: {audio.backend_name}\n")
    lines.append("| Hệ thống | Ngưỡng | Precision | Recall | F1 | Tỉ lệ báo nhầm (FPR) | TP/FP/TN/FN |")
    lines.append("|---|---|---|---|---|---|---|")
    lines.append(fmt_row("Đầu-cuối (mức cao nhất cuộc gọi)", "≥ trung bình", m))
    lines.append("")
    if rtf:
        lines.append(f"Hệ số thời gian thực (RTF) trung bình: **{sum(rtf) / len(rtf):.2f}** "
                     "(< 1 nghĩa là xử lý nhanh hơn thời gian thực). "
                     f"Số đoạn nghi giọng tổng hợp: {synth}.\n")
    if "synthetic_tts" in manifest.read_text(encoding="utf-8"):
        lines.append("> ⚠ Manifest chứa giọng TTS – kết quả này KHÔNG đại diện cho cuộc gọi thật.\n")


def main() -> None:
    ap = argparse.ArgumentParser(description="Đánh giá VishGuard trên tập kiểm thử riêng")
    ap.add_argument("--audio", type=Path, help="manifest CSV (path,label[,source]) cho đánh giá đầu-cuối")
    args = ap.parse_args()

    lines = [f"# Kết quả đánh giá VishGuard\n", f"_Chạy lúc {datetime.now():%d/%m/%Y %H:%M}_\n"]
    results, rows = eval_text(lines)
    if args.audio:
        eval_audio(args.audio, lines)

    # Cảnh báo trung thực
    warns = []
    if len(rows) < 100:
        warns.append(f"Tập kiểm thử chỉ có {len(rows)} mẫu – khoảng tin cậy rất rộng, chưa đủ để kết luận mạnh.")
    if any(m["f1"] >= 0.97 for m in results.values()):
        warns.append("Có F1 ≥ 97% – kết quả QUÁ ĐẸP. Kiểm tra rò rỉ dữ liệu (tập test có giống kịch bản train?) "
                     "và nhớ rằng tập test vẫn do người viết code soạn.")
    warns.append("Ưu tiên của hệ thống là GIẢM BÁO NHẦM: hãy đọc cột FPR trước cột Recall.")
    lines.append("## Lưu ý khi đưa vào báo cáo\n")
    lines.extend(f"- {w}" for w in warns)
    lines.append("")

    text = "\n".join(lines)
    REPORT.write_text(text, encoding="utf-8")
    print(text)
    print(f"\n(Đã ghi {REPORT.relative_to(ROOT)})")


if __name__ == "__main__":
    main()
