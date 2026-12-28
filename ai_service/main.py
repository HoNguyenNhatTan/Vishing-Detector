"""
main.py – Dịch vụ AI (FastAPI) của VishGuard.

Endpoint:
  GET  /health        – trạng thái, backend đang dùng (không cần token)
  POST /analyze       – phân tích 1 đoạn WAV (và/hoặc chữ), cần Bearer token từ PHP
  WS   /ws/stream     – nhận PCM16 liên tục, đẩy điểm realtime; tin nhắn đầu chứa token

Chạy (trong thư mục ai_service, đã kích hoạt venv):
  uvicorn main:app --host 127.0.0.1 --port 8000
Mô hình được nạp MỘT LẦN trong lifespan; mỗi đoạn xử lý trong thread pool để
không chặn vòng lặp sự kiện.
"""
from __future__ import annotations

import asyncio
import io
import json
import logging
import time
import uuid
import wave
from contextlib import asynccontextmanager
from dataclasses import dataclass

import numpy as np
from fastapi import FastAPI, File, Form, Header, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from audio_features import AudioAnalyzer, AudioResult
from config import settings
from external_api import ExternalAnalyzer
from fusion import CallStateStore, fuse
from rules_engine import RuleEngine
from security import AuthError, is_valid_uuid, mask_pii, verify_token
from stt import SpeechToText
from text_classifier import TextClassifier

logging.basicConfig(level=settings.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("vishing.main")
VERSION = "1.0.0"


class APIError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


@dataclass
class Engines:
    rules: RuleEngine | None = None
    stt: SpeechToText | None = None
    text: TextClassifier | None = None
    audio: AudioAnalyzer | None = None
    external: ExternalAnalyzer | None = None
    store: CallStateStore | None = None
    ws_sessions: int = 0
    ready: bool = False


engines = Engines()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Nạp mọi mô hình MỘT LẦN khi khởi động (quy tắc kiến trúc số 5)."""
    t0 = time.perf_counter()
    if len(settings.shared_secret) < 32:
        log.error("AI_SHARED_SECRET chưa cấu hình (>= 32 ký tự) – mọi request sẽ bị từ chối. Chạy scripts/setup_secrets.py")
    engines.rules = RuleEngine(settings.patterns_file)
    engines.audio = AudioAnalyzer(settings)
    engines.text = TextClassifier(settings, engines.rules)
    await run_in_threadpool(engines.text.load)
    engines.stt = SpeechToText(settings)
    await run_in_threadpool(engines.stt.load)
    engines.external = ExternalAnalyzer(settings)
    engines.store = CallStateStore(context_segments=settings.context_segments)
    engines.ready = True
    log.info("Sẵn sàng sau %.1f giây | STT=%s | văn bản=%s | âm thanh=%s | API ngoài=%s",
             time.perf_counter() - t0, engines.stt.name, engines.text.backend,
             engines.audio.backend_name, engines.external.status)
    yield
    engines.ready = False


app = FastAPI(title="VishGuard AI Service", version=VERSION, lifespan=lifespan)


@app.exception_handler(APIError)
async def _api_error_handler(_request: Request, exc: APIError):
    return JSONResponse(status_code=exc.status, content={"error": {"code": exc.code, "message": exc.message}})


@app.middleware("http")
async def _limit_body_size(request: Request, call_next):
    """Chặn sớm request quá lớn dựa trên Content-Length."""
    length = request.headers.get("content-length")
    if request.url.path == "/analyze" and length and length.isdigit() and int(length) > settings.max_upload_bytes + 16384:
        return JSONResponse(status_code=413, content={"error": {"code": "PAYLOAD_TOO_LARGE",
                                                                "message": "Dữ liệu gửi lên quá lớn"}})
    return await call_next(request)


# CORS chặt: chỉ cho trang web của hệ thống gọi; không dùng cookie.
# Thêm SAU CÙNG để nằm ngoài cùng -> cả phản hồi lỗi 413 cũng có header CORS.
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allowed_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
    max_age=600,
)


# =============================================================================
# Tiện ích âm thanh
# =============================================================================
def decode_wav(data: bytes) -> np.ndarray:
    """Đọc WAV PCM16 mono 16 kHz -> float32 [-1, 1]."""
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            if w.getnchannels() != 1 or w.getsampwidth() != 2 or w.getframerate() != settings.sample_rate:
                raise APIError(415, "UNSUPPORTED_AUDIO",
                               "Chỉ nhận WAV PCM 16-bit, mono, 16 kHz")
            frames = w.getnframes()
            if frames > settings.max_audio_seconds * settings.sample_rate:
                raise APIError(413, "AUDIO_TOO_LONG", f"Đoạn âm thanh dài quá {settings.max_audio_seconds:.0f} giây")
            raw = w.readframes(frames)
    except (wave.Error, EOFError):
        raise APIError(415, "INVALID_WAV", "File không phải WAV hợp lệ") from None
    return pcm16_to_float(raw)


def pcm16_to_float(raw: bytes) -> np.ndarray:
    if len(raw) % 2:
        raw = raw[:-1]
    return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0


# =============================================================================
# Lõi phân tích một đoạn (chạy trong thread pool)
# =============================================================================
def analyze_core(call_uuid: str, seq_no: int, audio: np.ndarray | None, text_hint: str | None,
                 hint_source: str = "webspeech", skip_stt: bool = False,
                 start_ms: int | None = None, end_ms: int | None = None) -> dict:
    t0 = time.perf_counter()
    state = engines.store.get(call_uuid)

    # 1) Âm thanh: đặc trưng + VAD (C++ -> Librosa -> NumPy)
    audio_res: AudioResult | None = None
    speech = False
    if audio is not None and audio.size:
        audio_res = engines.audio.analyze(audio, settings.sample_rate)
        speech = audio_res.speech_ratio >= 0.10

    # 2) Lời thoại: Whisper (cục bộ) thắng; không có thì dùng gợi ý từ trình duyệt
    transcript, text_source = "", None
    if speech and not skip_stt and engines.stt.available:
        transcript = engines.stt.transcribe(audio) or ""
        text_source = "whisper" if transcript else None
    if not transcript and text_hint:
        transcript, text_source = text_hint.strip(), hint_source
    transcript = mask_pii(transcript)[: settings.max_text_chars]

    # 3) Văn bản: xét cửa sổ ~30 giây gần nhất
    text_res = None
    if transcript:
        with state.lock:
            state.add_text(seq_no, transcript)
            context = state.context_text()
        text_res = engines.text.analyze(context)

    text_score = text_res.text_score if text_res else None
    reasons: list[dict] = list(text_res.reasons) if text_res else []

    # 4) Tầng API ngoài (mặc định TẮT): ý kiến thứ hai cho đoạn đáng ngờ
    if text_res is not None and engines.external.active:
        ext = engines.external.analyze(context, text_score)
        if ext is not None:
            w = settings.external_weight
            text_score = int(round((1 - w) * text_score + w * ext.score))
            reasons.append({"code": "EXTERNAL_LLM", "source": "external", "weight": round(ext.score * w, 1),
                            "detail": f"API ngoài ({ext.label}, {ext.score}/100): {ext.explanation}"})

    # 5) Fusion + chống báo nhầm + hysteresis
    audio_score = audio_res.audio_score if (audio_res and audio_res.evaluated) else None
    synthetic = bool(audio_res and audio_res.is_synthetic_suspected)
    if audio_res:
        reasons.extend(audio_res.reasons)
    fr = fuse(
        text_score, audio_score, synthetic, text_res.categories if text_res else [], state,
        medium=settings.threshold_medium, high=settings.threshold_high,
        audio_boost_weight=settings.audio_boost_weight, audio_boost_max=settings.audio_boost_max,
        synthetic_bonus=settings.synthetic_bonus, min_categories_for_high=settings.min_categories_for_high,
        downgrade_after=settings.downgrade_after, seq_no=seq_no,
    )
    reasons.extend(fr.reasons)

    # Gộp lý do trùng mã, sắp theo trọng số, giữ 8 lý do quan trọng nhất
    seen: dict[str, dict] = {}
    for r in reasons:
        code = r.get("code", "")
        if code not in seen or abs(r.get("weight", 0)) > abs(seen[code].get("weight", 0)):
            seen[code] = r
    merged = sorted(seen.values(), key=lambda r: -float(r.get("weight", 0)))[:8]
    out_reasons = [{"code": r["code"], "source": r.get("source", "text"), "detail": r.get("detail", "")} for r in merged]

    seg_ms = int(settings.segment_seconds * 1000)
    duration_ms = int(len(audio) / settings.sample_rate * 1000) if audio is not None else seg_ms
    s_ms = start_ms if start_ms is not None else seq_no * seg_ms
    return {
        "call_uuid": call_uuid,
        "seq_no": seq_no,
        "start_ms": s_ms,
        "end_ms": end_ms if end_ms is not None else s_ms + duration_ms,
        "transcript": transcript,
        "text_source": text_source,
        "text_score": text_score,
        "audio_score": audio_score,
        "final_score": fr.final_score,
        "level": fr.level,
        "segment_level": fr.segment_level,
        "reasons": out_reasons,
        "is_synthetic_suspected": synthetic,
        "speech_ratio": round(audio_res.speech_ratio, 3) if audio_res else None,
        "call_max_score": fr.call_max_score,
        "call_max_level": fr.call_max_level,
        "engine": {
            "stt": engines.stt.name if text_source == "whisper" else "off" if not engines.stt.available else "skipped",
            "text": engines.text.backend,
            "audio": engines.audio.backend_name,
            "external": engines.external.status,
        },
        "latency_ms": int((time.perf_counter() - t0) * 1000),
    }


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


# =============================================================================
# Endpoint HTTP
# =============================================================================
@app.get("/health")
async def health():
    return {
        "status": "ok" if engines.ready else "starting",
        "version": VERSION,
        "engines": {
            "stt": engines.stt.name if engines.stt else "off",
            "text": engines.text.backend if engines.text else "rules",
            "audio": engines.audio.backend_name if engines.audio else "numpy",
        },
        "audio_fallback": bool(engines.audio and engines.audio.fallback_reason),
        "external_api": engines.external.status if engines.external else "off",
    }


@app.post("/analyze")
async def analyze(
    call_uuid: str = Form(...),
    seq_no: int = Form(...),
    text: str | None = Form(None),
    text_source: str | None = Form(None),
    audio: UploadFile | None = File(None),
    authorization: str | None = Header(None),
):
    if not engines.ready:
        raise APIError(503, "NOT_READY", "AI service đang nạp mô hình, thử lại sau")
    if not is_valid_uuid(call_uuid):
        raise APIError(400, "INVALID_CALL_UUID", "call_uuid không hợp lệ")
    call_uuid = call_uuid.lower()
    try:
        verify_token(_bearer(authorization), secret=settings.shared_secret, required_scope="analyze",
                     call_uuid=call_uuid, issuer=settings.token_issuer)
    except AuthError as exc:
        raise APIError(500 if exc.code == "SERVER_MISCONFIGURED" else 401, exc.code, exc.message) from None
    if not 0 <= seq_no <= 100000:
        raise APIError(400, "INVALID_SEQ", "seq_no phải trong khoảng 0–100000")
    if text is not None and len(text) > settings.max_text_chars:
        raise APIError(400, "TEXT_TOO_LONG", f"text tối đa {settings.max_text_chars} ký tự")
    hint_source = text_source if text_source in ("webspeech", "manual") else "webspeech"

    pcm = None
    if audio is not None:
        data = await audio.read(settings.max_upload_bytes + 1)
        if len(data) > settings.max_upload_bytes:
            raise APIError(413, "PAYLOAD_TOO_LARGE", "File âm thanh quá lớn")
        if data:
            pcm = decode_wav(data)
    if pcm is None and not (text and text.strip()):
        raise APIError(400, "EMPTY", "Cần gửi audio hoặc text")

    return await run_in_threadpool(analyze_core, call_uuid, seq_no, pcm, text, hint_source)


# =============================================================================
# WebSocket: nhận PCM liên tục, đẩy điểm realtime
# =============================================================================
async def _ws_fail(ws: WebSocket, code: int, err: str, message: str) -> None:
    try:
        await ws.send_json({"type": "error", "code": err, "message": message})
        await ws.close(code=code)
    except Exception:  # noqa: BLE001 – client đã ngắt
        pass


@app.websocket("/ws/stream")
async def ws_stream(ws: WebSocket):
    origin = (ws.headers.get("origin") or "").rstrip("/")
    await ws.accept()
    if origin not in settings.allowed_origins:
        await _ws_fail(ws, 4403, "ORIGIN_NOT_ALLOWED", "Nguồn gốc (Origin) không được phép")
        return
    if not engines.ready:
        await _ws_fail(ws, 4503, "NOT_READY", "AI service đang nạp mô hình")
        return
    if engines.ws_sessions >= settings.max_ws_sessions:
        await _ws_fail(ws, 4429, "TOO_MANY_SESSIONS", "Quá nhiều phiên đồng thời")
        return

    # Tin nhắn đầu tiên: {"type":"start","token":...,"call_uuid":...}
    try:
        first = json.loads(await asyncio.wait_for(ws.receive_text(), timeout=10))
        call_uuid = str(first.get("call_uuid", "")).lower()
        if first.get("type") != "start" or not is_valid_uuid(call_uuid):
            raise ValueError("bad start")
        if int(first.get("sample_rate", 0)) != settings.sample_rate or first.get("encoding") != "pcm_s16le":
            await _ws_fail(ws, 4415, "UNSUPPORTED_AUDIO", "Chỉ nhận PCM 16-bit little-endian, 16 kHz")
            return
        verify_token(first.get("token"), secret=settings.shared_secret, required_scope="stream",
                     call_uuid=call_uuid, issuer=settings.token_issuer)
        start_seq = int(first.get("start_seq", 0))
        if not 0 <= start_seq <= 100000:
            raise ValueError("bad start_seq")
    except AuthError as exc:
        await _ws_fail(ws, 4401, exc.code, exc.message)
        return
    except (asyncio.TimeoutError, ValueError, TypeError, json.JSONDecodeError, WebSocketDisconnect):
        await _ws_fail(ws, 4400, "BAD_START", "Tin nhắn mở phiên không hợp lệ hoặc quá thời gian")
        return

    engines.ws_sessions += 1
    session_id = uuid.uuid4().hex[:12]
    seg_samples = int(settings.segment_seconds * settings.sample_rate)
    seg_bytes = seg_samples * 2
    max_bytes = settings.max_session_seconds * settings.sample_rate * 2
    buffer = bytearray()
    total_bytes = 0
    seq = start_seq
    hints: dict[int, list[str]] = {}
    queue: asyncio.Queue = asyncio.Queue()
    send_lock = asyncio.Lock()
    log.info("WS %s mở cho cuộc gọi %s (start_seq=%d)", session_id, call_uuid, start_seq)

    async def send(msg: dict) -> None:
        async with send_lock:
            await ws.send_json(msg)

    async def worker() -> None:
        """Xử lý tuần tự từng đoạn để giữ đúng thứ tự; máy chậm thì bỏ Whisper cho đoạn tồn đọng."""
        while True:
            item = await queue.get()
            if item is None:
                break
            seg_seq, chunk = item
            try:
                skip_stt = queue.qsize() >= settings.ws_backlog_skip_stt
                if skip_stt:
                    await send({"type": "warning", "code": "BACKLOG",
                                "message": "Máy xử lý chậm hơn thời gian thực – tạm dùng chữ từ trình duyệt cho đoạn tồn đọng"})
                # Chữ từ Web Speech thường đến trễ ~1 giây, nên lấy gợi ý lúc bắt đầu xử lý
                hint = " ".join(hints.pop(seg_seq, [])) or None
                pcm = pcm16_to_float(chunk)
                s_ms = int(seg_seq * settings.segment_seconds * 1000)
                e_ms = s_ms + int(len(pcm) / settings.sample_rate * 1000)
                try:
                    result = await run_in_threadpool(analyze_core, call_uuid, seg_seq, pcm, hint, "webspeech",
                                                     skip_stt, s_ms, e_ms)
                except Exception as exc:  # noqa: BLE001 – lỗi 1 đoạn không được làm sập cả phiên
                    log.exception("Lỗi phân tích đoạn %d: %s", seg_seq, exc)
                    await send({"type": "warning", "code": "SEGMENT_FAILED",
                                "message": f"Không phân tích được đoạn #{seg_seq}"})
                    continue
                await send({"type": "score", **result})
            except (WebSocketDisconnect, RuntimeError):
                break   # client đã ngắt kết nối

    worker_task = asyncio.create_task(worker())
    try:
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                break
            data = message.get("bytes")
            if data is not None:
                if len(data) > settings.max_ws_frame_bytes:
                    await _ws_fail(ws, 4413, "FRAME_TOO_LARGE", "Khối âm thanh quá lớn")
                    break
                total_bytes += len(data)
                if total_bytes > max_bytes:
                    await _ws_fail(ws, 4408, "SESSION_TOO_LONG", "Phiên vượt thời lượng tối đa")
                    break
                buffer.extend(data)
                while len(buffer) >= seg_bytes:
                    await queue.put((seq, bytes(buffer[:seg_bytes])))
                    del buffer[:seg_bytes]
                    seq += 1
                continue
            text = message.get("text")
            if text is None:
                continue
            try:
                msg = json.loads(text)
            except json.JSONDecodeError:
                continue
            if msg.get("type") == "text":
                s = int(msg.get("seq_no", seq))
                if start_seq <= s <= seq + 2 and len(hints) < 50:
                    hints.setdefault(s, []).append(str(msg.get("text", ""))[: settings.max_text_chars])
            elif msg.get("type") == "stop":
                if len(buffer) >= settings.sample_rate * 2:      # còn >= 1 giây thì phân tích nốt
                    await queue.put((seq, bytes(buffer)))
                    buffer.clear()
                await queue.put(None)
                await worker_task
                state = engines.store.get(call_uuid)
                await send({"type": "call_summary", "call_uuid": call_uuid, "segments": state.segments,
                            "max_score": state.max_score, "max_level": state.max_level, "level": state.level})
                await ws.close(code=1000)
                break
    except WebSocketDisconnect:
        pass
    finally:
        engines.ws_sessions -= 1
        if not worker_task.done():
            worker_task.cancel()
        log.info("WS %s đóng", session_id)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host=settings.host, port=settings.port, log_level=settings.log_level)
