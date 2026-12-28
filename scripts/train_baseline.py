"""
train_baseline.py – Huấn luyện mô hình văn bản BASELINE: TF-IDF (từ + ký tự)
+ Logistic Regression. Chạy vài giây trên CPU, dùng làm mốc so sánh với PhoBERT.

  ai_service\\.venv\\Scripts\\python.exe scripts\\train_baseline.py

- Chia train/val THEO KỊCH BẢN (GroupShuffleSplit theo template_id): câu sinh
  từ cùng một kịch bản không được nằm ở cả train lẫn val, nếu không điểm val
  sẽ "đẹp giả" do mô hình học thuộc mẫu.
- Nếu có data/test_separate/test_text.csv thì báo thêm kết quả trên tập đó.
- Mô hình cuối được train lại trên TOÀN BỘ dữ liệu tổng hợp rồi lưu vào
  ai_service/models/baseline_tfidf.joblib (dịch vụ AI tự nạp khi khởi động).
"""
from __future__ import annotations

import csv
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ai_service"))

try:
    import joblib
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import classification_report, confusion_matrix, f1_score, precision_score, recall_score
    from sklearn.model_selection import GroupShuffleSplit
    from sklearn.pipeline import FeatureUnion, Pipeline
    from sklearn.feature_extraction.text import TfidfVectorizer
except ImportError:
    sys.exit("Thiếu scikit-learn/joblib. Chạy trong venv: python -m pip install -r ai_service/requirements.txt")

from rules_engine import normalize  # noqa: E402  (cùng hàm chuẩn hóa với bộ luật)

DATA = ROOT / "data" / "synthetic" / "text_dataset.csv"
TEST = ROOT / "data" / "test_separate" / "test_text.csv"
OUT = ROOT / "ai_service" / "models" / "baseline_tfidf.joblib"


def load(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def build_model() -> Pipeline:
    return Pipeline([
        ("features", FeatureUnion([
            ("word", TfidfVectorizer(preprocessor=normalize, ngram_range=(1, 2), min_df=1, sublinear_tf=True)),
            ("char", TfidfVectorizer(preprocessor=normalize, analyzer="char_wb", ngram_range=(2, 5), min_df=2,
                                     sublinear_tf=True)),
        ])),
        ("clf", LogisticRegression(C=2.0, class_weight="balanced", max_iter=3000)),
    ])


def scores(y_true, y_pred) -> dict:
    return {
        "precision": round(precision_score(y_true, y_pred, zero_division=0), 4),
        "recall": round(recall_score(y_true, y_pred, zero_division=0), 4),
        "f1": round(f1_score(y_true, y_pred, zero_division=0), 4),
    }


def warn_if_too_good(name: str, s: dict, n: int) -> None:
    if s["f1"] >= 0.97:
        print(f"⚠ CẢNH BÁO: F1 trên {name} = {s['f1']:.1%} – QUÁ ĐẸP. Nhiều khả năng mô hình học thuộc mẫu câu "
              "của kịch bản tổng hợp. Đừng ghi con số này vào báo cáo như độ chính xác thật.")
    if n < 100:
        print(f"⚠ Tập {name} chỉ có {n} mẫu – khoảng tin cậy rất rộng, đừng kết luận mạnh.")


def main() -> None:
    if not DATA.is_file():
        sys.exit("Chưa có data/synthetic/text_dataset.csv – chạy: py scripts\\gen_synthetic.py")
    rows = load(DATA)
    texts = [r["text"] for r in rows]
    labels = [int(r["label"]) for r in rows]
    groups = [r["template_id"] for r in rows]
    print(f"Dữ liệu tổng hợp: {len(rows)} câu, {len(set(groups))} kịch bản")

    # 1) Đánh giá: chia theo kịch bản
    gss = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=42)
    tr, va = next(gss.split(texts, labels, groups))
    model = build_model()
    model.fit([texts[i] for i in tr], [labels[i] for i in tr])
    yv = [labels[i] for i in va]
    pv = model.predict([texts[i] for i in va])
    val = scores(yv, pv)
    print("\n=== VALIDATION (kịch bản CHƯA THẤY khi train) ===")
    print(classification_report(yv, pv, target_names=["bình thường", "lừa đảo"], digits=3, zero_division=0))
    print("Ma trận nhầm lẫn [[TN FP] [FN TP]]:", confusion_matrix(yv, pv).tolist())
    warn_if_too_good("validation", val, len(yv))

    report = {"trained_at": datetime.now().isoformat(timespec="seconds"), "n_train_rows": len(tr),
              "n_val_rows": len(va), "validation": val, "split": "GroupShuffleSplit theo template_id"}

    # 2) Tập kiểm thử KHÁC NGUỒN (nếu có)
    if TEST.is_file():
        trows = load(TEST)
        yt = [int(r["label"]) for r in trows]
        pt = model.predict([r["text"] for r in trows])
        test = scores(yt, pt)
        print(f"\n=== TEST_SEPARATE ({len(trows)} mẫu, nguồn khác) ===")
        print(classification_report(yt, pt, target_names=["bình thường", "lừa đảo"], digits=3, zero_division=0))
        print("Ma trận nhầm lẫn [[TN FP] [FN TP]]:", confusion_matrix(yt, pt).tolist())
        warn_if_too_good("test_separate", test, len(trows))
        report["test_separate"] = test
        if val["f1"] - test["f1"] > 0.15:
            print(f"→ F1 tụt {val['f1'] - test['f1']:.0%} khi sang dữ liệu khác nguồn: đúng như dự đoán, "
                  "dữ liệu tổng hợp không đại diện cho cuộc gọi thật.")

    # 3) Mô hình cuối: train trên toàn bộ dữ liệu tổng hợp
    final = build_model()
    final.fit(texts, labels)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": final, "meta": report}, OUT)
    OUT.with_suffix(".json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nĐã lưu {OUT.relative_to(ROOT)} – khởi động lại AI service để dùng (health: text=baseline-tfidf).")


if __name__ == "__main__":
    main()
