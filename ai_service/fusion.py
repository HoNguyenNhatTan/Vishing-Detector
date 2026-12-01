"""
fusion.py – Gộp điểm văn bản + âm thanh thành điểm rủi ro cuối và mức cảnh báo.

Nguyên tắc (ưu tiên GIẢM BÁO NHẦM):
  1. Văn bản là bằng chứng chính. Âm thanh chỉ CỘNG THÊM (tối đa AUDIO_BOOST_MAX),
     không kéo điểm văn bản xuống (trung bình có trọng số sẽ làm điểm 90 của văn
     bản tụt còn 63 khi giọng bình thường -> bỏ sót).
  2. Chỉ riêng âm thanh/giọng nghi tổng hợp -> tối đa mức TRUNG BÌNH.
  3. Lên mức CAO cần: 2 đoạn liên tiếp >= ngưỡng cao, HOẶC >= 2 nhóm dấu hiệu khác nhau.
  4. Hạ mức từ từ (hysteresis): phải DOWNGRADE_AFTER đoạn thấp hơn liên tiếp mới hạ 1 bậc,
     để đèn cảnh báo không nhấp nháy.
Trạng thái mỗi cuộc gọi giữ trong RAM (CallStateStore), tự dọn sau 1 giờ.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field

LEVELS = ("low", "medium", "high")
RANK = {name: i for i, name in enumerate(LEVELS)}


@dataclass
class CallState:
    call_uuid: str
    context_segments: int = 8
    created: float = field(default_factory=time.time)
    last_seen: float = field(default_factory=time.time)
    texts: deque = field(default_factory=deque)            # (seq_no, transcript)
    categories: deque = field(default_factory=deque)       # (seq_no, set nhóm dấu hiệu)
    last_raw_score: int = 0
    level: str = "low"
    lower_streak: int = 0
    max_score: int = 0
    max_level: str = "low"
    segments: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock)

    def add_text(self, seq_no: int, text: str) -> None:
        if not text:
            return
        self.texts.append((seq_no, text))
        while len(self.texts) > self.context_segments:
            self.texts.popleft()

    def context_text(self) -> str:
        """Lời thoại ~30 giây gần nhất (đoạn 4 giây quá ít chữ để phân loại)."""
        return ". ".join(t for _, t in sorted(self.texts, key=lambda x: x[0]))

    def add_categories(self, seq_no: int, cats: list[str]) -> None:
        self.categories.append((seq_no, {c for c in cats if c != "benign"}))
        while len(self.categories) > self.context_segments:
            self.categories.popleft()

    def window_categories(self) -> set[str]:
        out: set[str] = set()
        for _, cats in self.categories:
            out |= cats
        return out


class CallStateStore:
    """Lưu trạng thái theo call_uuid, an toàn đa luồng, tự dọn bản ghi cũ."""

    def __init__(self, context_segments: int = 8, ttl_seconds: int = 3600, max_calls: int = 500):
        self.context_segments = context_segments
        self.ttl = ttl_seconds
        self.max_calls = max_calls
        self._data: dict[str, CallState] = {}
        self._lock = threading.Lock()

    def get(self, call_uuid: str) -> CallState:
        now = time.time()
        with self._lock:
            st = self._data.get(call_uuid)
            if st is None:
                self._cleanup(now)
                st = CallState(call_uuid=call_uuid, context_segments=self.context_segments)
                self._data[call_uuid] = st
            st.last_seen = now
            return st

    def _cleanup(self, now: float) -> None:
        for k in [k for k, v in self._data.items() if now - v.last_seen > self.ttl]:
            del self._data[k]
        if len(self._data) >= self.max_calls:
            oldest = sorted(self._data.items(), key=lambda kv: kv[1].last_seen)[: len(self._data) - self.max_calls + 1]
            for k, _ in oldest:
                del self._data[k]


@dataclass
class FusionResult:
    final_score: int
    level: str             # mức đã làm mượt (hiển thị cho nhân viên)
    segment_level: str     # mức thô của riêng đoạn này
    reasons: list[dict]
    call_max_score: int
    call_max_level: str


def level_of(score: int, medium: int, high: int) -> str:
    if score >= high:
        return "high"
    if score >= medium:
        return "medium"
    return "low"


def fuse(
    text_score: int | None,
    audio_score: int | None,
    synthetic: bool,
    categories: list[str],
    state: CallState,
    *,
    medium: int = 40,
    high: int = 70,
    audio_boost_weight: float = 0.3,
    audio_boost_max: int = 20,
    synthetic_bonus: int = 10,
    min_categories_for_high: int = 2,
    downgrade_after: int = 3,
    seq_no: int = 0,
) -> FusionResult:
    reasons: list[dict] = []
    if text_score is None and audio_score is None:
        score = 0.0
    elif text_score is None:
        # Không có chữ (STT tắt/lỗi): chỉ dựa âm thanh, giảm trọng số
        score = 0.6 * float(audio_score or 0)
    else:
        score = float(text_score)
        if audio_score:
            boost = min(float(audio_boost_max), audio_boost_weight * audio_score)
            if boost >= 1:
                score += boost
                reasons.append({"code": "AUDIO_BOOST", "source": "fusion", "weight": round(boost, 1),
                                "detail": f"Đặc trưng âm thanh bất thường cộng thêm {boost:.0f} điểm"})
        if synthetic and text_score >= medium:
            score += synthetic_bonus
            reasons.append({"code": "SYNTHETIC_PLUS_SCRIPT", "source": "fusion", "weight": synthetic_bonus,
                            "detail": "Giọng nghi tổng hợp kết hợp nội dung đáng ngờ"})

    # Quy tắc 2: âm thanh một mình tối đa mức trung bình
    if text_score is None or text_score < medium:
        if score >= high:
            score = high - 1
        if synthetic and score < medium:
            score = medium
            reasons.append({"code": "SYNTHETIC_VOICE", "source": "fusion", "weight": 0,
                            "detail": "Giọng có dấu hiệu tổng hợp/bất thường – hãy xác minh danh tính người gọi"})

    raw = int(max(0, min(100, round(score))))

    with state.lock:
        state.add_categories(seq_no, categories)
        cats = state.window_categories()
        final = raw
        seg_level = level_of(final, medium, high)

        # Quy tắc 3: điều kiện lên mức cao
        if seg_level == "high":
            consecutive = state.last_raw_score >= high
            if not consecutive and len(cats) < min_categories_for_high:
                final = high - 1
                seg_level = "medium"
                reasons.append({"code": "HIGH_PENDING", "source": "fusion", "weight": 0,
                                "detail": "Điểm cao lần đầu, chỉ 1 nhóm dấu hiệu – chờ đoạn tiếp theo xác nhận"})
        state.last_raw_score = raw

        # Quy tắc 4: hysteresis
        if RANK[seg_level] >= RANK[state.level]:
            state.level = seg_level
            state.lower_streak = 0
        else:
            state.lower_streak += 1
            if state.lower_streak >= downgrade_after:
                state.level = LEVELS[RANK[state.level] - 1]
                state.lower_streak = 0

        state.segments += 1
        state.max_score = max(state.max_score, final)
        if RANK[state.level] > RANK[state.max_level]:
            state.max_level = state.level
        return FusionResult(final_score=final, level=state.level, segment_level=seg_level, reasons=reasons,
                            call_max_score=state.max_score, call_max_level=state.max_level)
