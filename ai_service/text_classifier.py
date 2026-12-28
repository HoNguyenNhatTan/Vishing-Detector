"""
text_classifier.py – Phân loại kịch bản lừa đảo từ lời thoại.

Thứ tự ưu tiên (tự chọn khi khởi động, nạp MỘT LẦN):
  1. PhoBERT đã fine-tune (models/phobert-vishing, train bằng notebook)
  2. Baseline TF-IDF + Logistic Regression (models/baseline_tfidf.joblib,
     train bằng scripts/train_baseline.py – chạy được trên CPU trong vài giây)
  3. Chỉ luật từ khóa (khi chưa có mô hình nào)

Điểm văn bản = trộn xác suất mô hình với điểm luật (luật đóng vai trò "prior"
và giúp giải thích). Chống báo nhầm: mô hình nghi ngờ nhưng KHÔNG khớp dấu
hiệu cụ thể nào thì giữ tối đa ở mức trung bình.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

from config import Settings
from rules_engine import RuleEngine, RuleResult, js_round

log = logging.getLogger("vishing.text")


@dataclass
class TextResult:
    text_score: int
    rule: RuleResult
    model_prob: float | None
    backend: str
    reasons: list[dict] = field(default_factory=list)

    @property
    def categories(self) -> list[str]:
        return self.rule.categories


class TextClassifier:
    def __init__(self, settings: Settings, rules: RuleEngine):
        self.settings = settings
        self.rules = rules
        self.backend = "rules"
        self._phobert = None
        self._tokenizer = None
        self._segment = None
        self._baseline = None
        self._scam_index = 1
        self.error: str | None = None

    # ------------------------------------------------------------------ nạp
    def load(self) -> None:
        if self._try_load_phobert():
            self.backend = "phobert"
        elif self._try_load_baseline():
            self.backend = "baseline-tfidf"
        else:
            self.backend = "rules"
            log.warning("Chưa có mô hình văn bản -> chỉ dùng luật từ khóa. "
                        "Chạy scripts/train_baseline.py hoặc notebook để có mô hình.")

    def _try_load_phobert(self) -> bool:
        model_dir: Path = self.settings.text_model_dir
        if not (model_dir / "config.json").is_file():
            return False
        try:
            import torch
            from transformers import AutoModelForSequenceClassification, AutoTokenizer
        except ImportError as exc:
            self.error = f"Có mô hình PhoBERT nhưng thiếu torch/transformers: {exc}"
            log.warning(self.error)
            return False
        try:
            meta = {}
            meta_file = model_dir / "vd_meta.json"
            if meta_file.is_file():
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
            if meta.get("word_segmented", True):
                try:
                    from pyvi import ViTokenizer
                    self._segment = ViTokenizer.tokenize
                except ImportError:
                    log.warning("Thiếu pyvi – PhoBERT cần tách từ, kết quả có thể kém đi")
            labels = meta.get("labels", ["legit", "scam"])
            self._scam_index = labels.index("scam") if "scam" in labels else 1
            torch.set_num_threads(max(1, self.settings.whisper_threads))
            self._tokenizer = AutoTokenizer.from_pretrained(str(model_dir))
            self._phobert = AutoModelForSequenceClassification.from_pretrained(str(model_dir))
            self._phobert.eval()
            log.info("Đã nạp PhoBERT từ %s", model_dir)
            return True
        except Exception as exc:  # noqa: BLE001
            self.error = f"Lỗi nạp PhoBERT: {exc}"
            log.exception(self.error)
            return False

    def _try_load_baseline(self) -> bool:
        path: Path = self.settings.baseline_model_path
        if not path.is_file():
            return False
        try:
            import joblib
            bundle = joblib.load(path)
            model = bundle["model"] if isinstance(bundle, dict) else bundle
            classes = list(getattr(model, "classes_", [0, 1]))
            self._scam_index = classes.index(1) if 1 in classes else len(classes) - 1
            self._baseline = model
            log.info("Đã nạp baseline TF-IDF từ %s", path)
            return True
        except Exception as exc:  # noqa: BLE001
            self.error = f"Lỗi nạp baseline: {exc}"
            log.exception(self.error)
            return False

    # ------------------------------------------------------------- dự đoán
    def predict_proba(self, text: str) -> float | None:
        """Xác suất là kịch bản lừa đảo (0..1), None nếu không có mô hình."""
        if not text.strip():
            return None
        if self._phobert is not None:
            import torch
            inp = self._segment(text) if self._segment else text
            enc = self._tokenizer(inp, truncation=True, max_length=256, return_tensors="pt")
            with torch.no_grad():
                logits = self._phobert(**enc).logits
            probs = torch.softmax(logits, dim=-1)[0]
            return float(probs[self._scam_index])
        if self._baseline is not None:
            return float(self._baseline.predict_proba([text])[0][self._scam_index])
        return None

    def analyze(self, text: str) -> TextResult:
        rule = self.rules.analyze(text)
        prob = self.predict_proba(text)
        reasons = [dict(r) for r in rule.reasons]
        if prob is None:
            score = rule.score
        else:
            blend = self.settings.model_rule_blend
            score = js_round((1 - blend) * prob * 100 + blend * rule.score)
            if prob >= 0.5:
                reasons.append({
                    "code": "MODEL_SCAM_PROB", "source": "text", "weight": round(prob * 30, 1),
                    "detail": f"Mô hình {self.backend}: xác suất giống kịch bản lừa đảo {prob:.0%}",
                })
            # Mô hình nghi ngờ nhưng không có dấu hiệu cụ thể -> giữ mức trung bình
            risky = [c for c in rule.categories if c != "benign"]
            if not risky and score >= self.settings.threshold_high:
                score = self.settings.threshold_high - 1
                reasons.append({
                    "code": "MODEL_ONLY_GATED", "source": "text", "weight": 0,
                    "detail": "Chỉ mô hình nghi ngờ, chưa thấy dấu hiệu cụ thể – giữ mức trung bình",
                })
            # Lời khuyên an toàn rõ ràng -> tin luật hơn mô hình
            if any(r["code"] == "SAFE_ADVICE" for r in rule.reasons):
                score = min(score, max(rule.score, self.settings.threshold_medium - 1))
        # Đổi nguồn lý do "rules" thành "text" để giao diện biết đây là kết quả tầng AI
        for r in reasons:
            if r.get("source") == "rules":
                r["source"] = "text"
        return TextResult(text_score=max(0, min(100, score)), rule=rule, model_prob=prob,
                          backend=self.backend, reasons=reasons)
