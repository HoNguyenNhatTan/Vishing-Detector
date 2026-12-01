"""
stt.py – Chuyển giọng nói thành chữ bằng faster-whisper, chạy CỤC BỘ trên CPU
(không gửi âm thanh ra ngoài). Mô hình nạp MỘT LẦN khi khởi động.

Máy yếu: WHISPER_MODEL=base (nhanh hơn, kém chính xác hơn); mặc định small int8.
Whisper hay "bịa chữ" (hallucination) khi gặp im lặng/nhiễu, ví dụ câu
"Hãy subscribe cho kênh..." -> lọc bằng danh sách cụm từ + ngưỡng no_speech.
"""
from __future__ import annotations

import logging
import threading
import time

import numpy as np

from config import Settings

log = logging.getLogger("vishing.stt")

# Cụm từ Whisper hay bịa ra trên âm thanh im lặng (dữ liệu YouTube tiếng Việt)
_HALLUCINATIONS = (
    "subscribe", "đăng ký kênh", "ghiền mì gõ", "video hấp dẫn", "cảm ơn các bạn đã theo dõi",
    "hẹn gặp lại các bạn", "vietsub", "la la school", "nhớ like và", "bấm chuông",
)


class SpeechToText:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.model = None
        self.name = "off"
        self.error: str | None = None
        self._lock = threading.Lock()   # Whisper xử lý tuần tự cho ổn định trên CPU yếu

    @property
    def available(self) -> bool:
        return self.model is not None

    def load(self) -> None:
        if not self.settings.stt_enabled:
            self.name = "off"
            log.info("STT bị tắt bằng STT_ENABLED=false")
            return
        try:
            from faster_whisper import WhisperModel  # import muộn: thiếu thư viện thì hệ thống vẫn chạy
        except ImportError as exc:
            self.error = f"Chưa cài faster-whisper: {exc}"
            log.warning(self.error)
            return
        t0 = time.perf_counter()
        try:
            self.model = WhisperModel(
                self.settings.whisper_model,
                device=self.settings.whisper_device,
                compute_type=self.settings.whisper_compute_type,
                cpu_threads=self.settings.whisper_threads,
            )
            self.name = f"whisper-{self.settings.whisper_model}-{self.settings.whisper_compute_type}"
            log.info("Đã nạp %s trong %.1f giây", self.name, time.perf_counter() - t0)
        except Exception as exc:  # noqa: BLE001 – lỗi tải mô hình không được làm sập dịch vụ
            self.error = f"Không nạp được Whisper: {exc}"
            self.model = None
            log.exception(self.error)

    @staticmethod
    def _is_hallucination(text: str) -> bool:
        t = text.lower()
        return any(h in t for h in _HALLUCINATIONS)

    def transcribe(self, audio: np.ndarray) -> str | None:
        """audio: float32 mono 16 kHz trong [-1, 1]. Trả None nếu STT không khả dụng."""
        if self.model is None:
            return None
        if audio.size < self.settings.sample_rate // 2:   # < 0,5 giây: bỏ qua
            return ""
        with self._lock:
            segments, _info = self.model.transcribe(
                audio.astype(np.float32, copy=False),
                language="vi",
                task="transcribe",
                beam_size=self.settings.whisper_beam_size,
                temperature=0.0,
                vad_filter=False,                 # đã có VAD riêng ở audio_features
                condition_on_previous_text=False, # giảm lặp chữ/bịa chữ giữa các đoạn
                without_timestamps=True,
            )
            parts: list[str] = []
            for seg in segments:
                text = (seg.text or "").strip()
                if not text:
                    continue
                if seg.no_speech_prob > 0.6 and seg.avg_logprob < -1.0:
                    continue
                if self._is_hallucination(text):
                    continue
                parts.append(text)
        return " ".join(parts).strip()
