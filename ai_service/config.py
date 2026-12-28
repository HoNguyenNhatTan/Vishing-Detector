"""
config.py – Cấu hình tầng AI Python.

Đọc từ biến môi trường và file ai_service/.env (tự viết bộ đọc .env để
không phụ thuộc thư viện ngoài). Tạo .env bằng: py scripts\\setup_secrets.py

Tầng API ngoài (external API) MẶC ĐỊNH TẮT. Muốn bật phải đặt CẢ HAI:
  EXTERNAL_API_ENABLED=true
  EXTERNAL_DATA_IS_DEMO_OR_ANONYMIZED=true   (cam kết dữ liệu là demo/đã ẩn danh)
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent


def _load_dotenv(path: Path) -> None:
    """Đọc file .env dạng KEY=VALUE; biến môi trường có sẵn được ưu tiên."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        os.environ.setdefault(key, value)


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def _env_bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def _env_list(name: str, default: str) -> tuple[str, ...]:
    return tuple(x.strip().rstrip("/") for x in os.environ.get(name, default).split(",") if x.strip())


def _path(name: str, default: Path) -> Path:
    v = os.environ.get(name)
    if not v:
        return default
    p = Path(v)
    return p if p.is_absolute() else (BASE_DIR / p).resolve()


@dataclass(frozen=True)
class Settings:
    # Máy chủ
    host: str
    port: int
    log_level: str
    # Bảo mật
    shared_secret: str
    token_issuer: str
    allowed_origins: tuple[str, ...]
    # Speech-to-text
    stt_enabled: bool
    whisper_model: str
    whisper_device: str
    whisper_compute_type: str
    whisper_beam_size: int
    whisper_threads: int
    # Văn bản
    text_model_dir: Path
    baseline_model_path: Path
    patterns_file: Path
    model_rule_blend: float
    # Âm thanh
    audio_backend: str
    sample_rate: int
    segment_seconds: float
    max_audio_seconds: float
    max_upload_bytes: int
    max_text_chars: int
    audio_f0_std_min: float
    audio_digital_silence_max: float
    audio_mfcc_delta_min: float
    # Fusion
    context_segments: int
    threshold_medium: int
    threshold_high: int
    audio_boost_weight: float
    audio_boost_max: int
    synthetic_bonus: int
    min_categories_for_high: int
    downgrade_after: int
    # WebSocket
    max_ws_sessions: int
    max_ws_frame_bytes: int
    max_session_seconds: int
    ws_backlog_skip_stt: int
    # Tầng API ngoài (mặc định TẮT)
    external_api_enabled: bool
    external_data_is_demo_or_anonymized: bool
    external_api_key: str
    external_model: str
    external_timeout: float
    external_weight: float

    @property
    def external_api_active(self) -> bool:
        """Chỉ hoạt động khi bật VÀ cam kết dữ liệu là demo/ẩn danh VÀ có khóa."""
        return self.external_api_enabled and self.external_data_is_demo_or_anonymized and bool(self.external_api_key)


def load_settings() -> Settings:
    _load_dotenv(BASE_DIR / ".env")
    return Settings(
        host=_env("AI_HOST", "127.0.0.1"),
        port=_env_int("AI_PORT", 8000),
        log_level=_env("LOG_LEVEL", "info"),
        shared_secret=_env("AI_SHARED_SECRET", ""),
        token_issuer=_env("TOKEN_ISSUER", "vishing-web"),
        allowed_origins=_env_list("ALLOWED_ORIGINS", "http://localhost,http://127.0.0.1"),
        stt_enabled=_env_bool("STT_ENABLED", True),
        whisper_model=_env("WHISPER_MODEL", "small"),
        whisper_device=_env("WHISPER_DEVICE", "cpu"),
        whisper_compute_type=_env("WHISPER_COMPUTE_TYPE", "int8"),
        whisper_beam_size=_env_int("WHISPER_BEAM_SIZE", 1),
        whisper_threads=_env_int("WHISPER_THREADS", max(1, (os.cpu_count() or 2) // 2)),
        text_model_dir=_path("TEXT_MODEL_DIR", BASE_DIR / "models" / "phobert-vishing"),
        baseline_model_path=_path("BASELINE_MODEL_PATH", BASE_DIR / "models" / "baseline_tfidf.joblib"),
        patterns_file=_path("PATTERNS_FILE", PROJECT_DIR / "web" / "assets" / "data" / "scam_patterns.json"),
        model_rule_blend=_env_float("MODEL_RULE_BLEND", 0.25),
        audio_backend=_env("AUDIO_BACKEND", "auto").lower(),
        sample_rate=16000,
        segment_seconds=min(5.0, max(3.0, _env_float("SEGMENT_SECONDS", 4.0))),
        max_audio_seconds=_env_float("MAX_AUDIO_SECONDS", 6.0),
        max_upload_bytes=_env_int("MAX_UPLOAD_BYTES", 1_048_576),
        max_text_chars=_env_int("MAX_TEXT_CHARS", 2000),
        audio_f0_std_min=_env_float("AUDIO_F0_STD_MIN", 1.5),
        audio_digital_silence_max=_env_float("AUDIO_DIGITAL_SILENCE_MAX", 0.05),
        audio_mfcc_delta_min=_env_float("AUDIO_MFCC_DELTA_MIN", 1.2),
        context_segments=_env_int("CONTEXT_SEGMENTS", 8),
        threshold_medium=_env_int("THRESHOLD_MEDIUM", 40),
        threshold_high=_env_int("THRESHOLD_HIGH", 70),
        audio_boost_weight=_env_float("AUDIO_BOOST_WEIGHT", 0.3),
        audio_boost_max=_env_int("AUDIO_BOOST_MAX", 20),
        synthetic_bonus=_env_int("SYNTHETIC_BONUS", 10),
        min_categories_for_high=_env_int("MIN_CATEGORIES_FOR_HIGH", 2),
        downgrade_after=_env_int("DOWNGRADE_AFTER", 3),
        max_ws_sessions=_env_int("MAX_WS_SESSIONS", 4),
        max_ws_frame_bytes=_env_int("MAX_WS_FRAME_BYTES", 65536),
        max_session_seconds=_env_int("MAX_SESSION_SECONDS", 1800),
        ws_backlog_skip_stt=_env_int("WS_BACKLOG_SKIP_STT", 3),
        external_api_enabled=_env_bool("EXTERNAL_API_ENABLED", False),
        external_data_is_demo_or_anonymized=_env_bool("EXTERNAL_DATA_IS_DEMO_OR_ANONYMIZED", False),
        external_api_key=_env("EXTERNAL_API_KEY", ""),
        external_model=_env("EXTERNAL_MODEL", "claude-opus-5-5"),
        external_timeout=_env_float("EXTERNAL_TIMEOUT", 15.0),
        external_weight=min(0.5, max(0.0, _env_float("EXTERNAL_WEIGHT", 0.2))),
    )


settings = load_settings()
