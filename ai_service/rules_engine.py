"""
rules_engine.py – Bộ luật từ khóa phía Python.

Sao y THUẬT TOÁN của web/assets/js/rules.js và đọc CHUNG file
web/assets/data/scam_patterns.json, nên điểm luật hai bên giống nhau.
Dùng để: (1) giải thích lý do (reasons) cho kết quả AI, (2) làm "prior" trộn
với mô hình, (3) chạy dự phòng khi chưa có mô hình đã train.
"""
from __future__ import annotations

import json
import math
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

_NON_WORD = re.compile(r"[\W_]+", re.UNICODE)


def normalize(text: str | None) -> str:
    """NFC, chữ thường, mọi ký tự không phải chữ/số thành khoảng trắng."""
    s = unicodedata.normalize("NFC", text or "").lower()
    return _NON_WORD.sub(" ", s).strip()


def strip_diacritics(text: str) -> str:
    s = unicodedata.normalize("NFD", text)
    s = "".join(ch for ch in s if not ("̀" <= ch <= "ͯ"))
    s = s.replace("đ", "d").replace("Đ", "D")
    return unicodedata.normalize("NFC", s)


def js_round(x: float) -> int:
    """Làm tròn giống Math.round của JS (Python round() là làm tròn kiểu ngân hàng)."""
    return math.floor(x + 0.5)


@dataclass
class _Keyword:
    raw: str
    acc: str
    plain: str


@dataclass
class _Pattern:
    code: str
    name: str
    category: str
    weight: float
    advice: str
    keywords: list[_Keyword]


@dataclass
class RuleResult:
    score: int = 0
    level: str = "low"
    reasons: list[dict] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    capped: bool = False
    highlights: list[str] = field(default_factory=list)


class RuleEngine:
    def __init__(self, patterns_file: str | Path):
        raw = json.loads(Path(patterns_file).read_text(encoding="utf-8"))
        th = raw.get("thresholds", {})
        self.medium = int(th.get("medium", 40))
        self.high = int(th.get("high", 70))
        self.factor = float(raw.get("same_category_factor", 0.5))
        self.min_cats = int(raw.get("min_categories_for_high", 2))
        self.combos = list(raw.get("combos", []))
        self.patterns: list[_Pattern] = []
        for p in raw.get("patterns", []):
            kws = []
            for k in p.get("keywords", []):
                acc = normalize(k)
                if acc:
                    kws.append(_Keyword(raw=k, acc=acc, plain=strip_diacritics(acc)))
            self.patterns.append(_Pattern(
                code=p["code"], name=p["name"], category=p["category"],
                weight=float(p.get("weight", 0)), advice=p.get("advice", ""), keywords=kws,
            ))
        self.by_code = {p.code: p for p in self.patterns}

    def level_of(self, score: int) -> str:
        if score >= self.high:
            return "high"
        if score >= self.medium:
            return "medium"
        return "low"

    def analyze(self, text: str | None) -> RuleResult:
        norm = normalize(text)
        if not norm:
            return RuleResult()
        plain = strip_diacritics(norm)
        accented = plain != norm
        hay = f" {norm if accented else plain} "

        # 1) Tìm mẫu khớp
        matches: list[tuple[_Pattern, list[str]]] = []
        for p in self.patterns:
            hits = [k.raw for k in p.keywords if f" {k.acc if accented else k.plain} " in hay]
            if hits:
                matches.append((p, hits))

        # 2) Cộng điểm theo nhóm (mẫu mạnh nhất đủ điểm, các mẫu sau x factor)
        by_cat: dict[str, list[tuple[_Pattern, list[str]]]] = {}
        for p, hits in matches:
            if p.weight > 0:
                by_cat.setdefault(p.category, []).append((p, hits))

        score = 0.0
        reasons: list[dict] = []
        for cat, items in by_cat.items():
            items.sort(key=lambda m: (-m[0].weight, m[0].code))
            for i, (p, hits) in enumerate(items):
                w = p.weight if i == 0 else p.weight * self.factor
                score += w
                reasons.append({
                    "code": p.code, "name": p.name, "category": cat, "source": "rules", "weight": w,
                    "hits": hits, "detail": f"{p.name}: “" + "”, “".join(hits[:3]) + "”",
                })
        categories = list(by_cat.keys())

        # 3) Điểm cộng khi các nhóm xuất hiện cùng nhau
        for c in self.combos:
            if all(cat in categories for cat in c.get("if_all", [])):
                score += float(c["bonus"])
                reasons.append({
                    "code": c["code"], "name": c["detail"], "category": "combo", "source": "rules",
                    "weight": float(c["bonus"]), "hits": [], "detail": c["detail"],
                })

        # 4) Trừ điểm (lời khuyên an toàn / kênh chính thức)
        for p, hits in matches:
            if p.weight < 0:
                score += p.weight
                reasons.append({
                    "code": p.code, "name": p.name, "category": p.category, "source": "rules", "weight": p.weight,
                    "hits": hits, "detail": f"{p.name}: “" + "”, “".join(hits[:3]) + "”",
                })

        final = max(0, min(100, js_round(score)))
        level = self.level_of(final)
        capped = False
        if level == "high" and len(categories) < self.min_cats:
            final = self.high - 1
            level = "medium"
            capped = True
            reasons.append({
                "code": "HIGH_GATED", "name": "Giới hạn mức", "category": "meta", "source": "rules", "weight": 0,
                "hits": [], "detail": f"Chưa đủ {self.min_cats} nhóm dấu hiệu khác nhau nên giữ ở mức trung bình (giảm báo nhầm)",
            })
        reasons.sort(key=lambda r: -r["weight"])

        highlights: list[str] = []
        for _, hits in matches:
            for h in hits:
                if h not in highlights:
                    highlights.append(h)
        return RuleResult(score=final, level=level, reasons=reasons, categories=categories,
                          capped=capped, highlights=highlights)

    def advice_for(self, code: str) -> str:
        p = self.by_code.get(code)
        return p.advice if p else ""
