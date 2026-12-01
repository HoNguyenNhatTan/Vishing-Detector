"""
audio_features.py – Đặc trưng âm thanh + phát hiện giọng bất thường/nghi tổng hợp.

CƠ CHẾ FALLBACK (quy tắc kiến trúc số 3):
  1. "cpp"     : module C++ audio_core (pybind11) – nhanh nhất
  2. "librosa" : nếu C++ chưa build/lỗi -> dùng Librosa
  3. "numpy"   : nếu cả Librosa cũng không có -> cài đặt NumPy thuần
Các backend dùng CÙNG tham số (frame 512, hop 160, n_fft 512, 26 mel, 13 MFCC,
center=False) nên kết quả gần như trùng nhau. Nếu C++ lỗi lúc đang chạy,
hệ thống tự chuyển sang backend dự phòng và ghi log.

⚠ Phát hiện "giọng nghi tổng hợp" ở đây là HEURISTIC đơn giản (ngữ điệu quá
đều, khoảng lặng số tuyệt đối, phổ quá mượt) – chỉ là DẤU HIỆU THAM KHẢO,
không phải bộ phát hiện deepfake. Ngưỡng cần hiệu chỉnh trên dữ liệu thật.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np

from config import Settings

log = logging.getLogger("vishing.audio")

FRAME_LENGTH = 512      # 32 ms @16 kHz
HOP_LENGTH = 160        # 10 ms
N_FFT = 512
N_MELS = 26
N_MFCC = 13
TOP_DB = 80.0
VAD_MARGIN_DB = 10.0
VAD_MIN_DB = -50.0
VAD_PERCENTILE = 0.10
VAD_HANGOVER = 8
F0_MIN, F0_MAX = 70.0, 400.0


# =============================================================================
# Cài đặt NumPy thuần – CÙNG thuật toán với cpp_audio/src/*.cpp (dùng làm
# chuẩn để kiểm thử C++ và làm backend dự phòng cuối cùng)
# =============================================================================
def frame_signal(y: np.ndarray, frame_length: int, hop: int) -> np.ndarray:
    n = 0 if len(y) < frame_length else 1 + (len(y) - frame_length) // hop
    if n == 0:
        return np.zeros((0, frame_length), dtype=np.float64)
    idx = np.arange(frame_length)[None, :] + hop * np.arange(n)[:, None]
    return y[idx].astype(np.float64)


def np_rms(y: np.ndarray, frame_length: int = FRAME_LENGTH, hop: int = HOP_LENGTH) -> np.ndarray:
    fr = frame_signal(y, frame_length, hop)
    return np.sqrt(np.mean(fr * fr, axis=1)) if len(fr) else np.zeros(0)


def np_zcr(y: np.ndarray, frame_length: int = FRAME_LENGTH, hop: int = HOP_LENGTH) -> np.ndarray:
    fr = frame_signal(y, frame_length, hop)
    if not len(fr):
        return np.zeros(0)
    t = np.where(np.abs(fr) <= 1e-10, 0.0, fr)       # giá trị rất nhỏ coi như 0 (dương)
    neg = np.signbit(t)
    return (neg[:, 1:] != neg[:, :-1]).sum(axis=1) / frame_length


def hann_periodic(n: int) -> np.ndarray:
    return 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(n) / n)


def np_stft_mag(y: np.ndarray, n_fft: int = N_FFT, hop: int = HOP_LENGTH) -> np.ndarray:
    fr = frame_signal(y, n_fft, hop)
    if not len(fr):
        return np.zeros((0, n_fft // 2 + 1))
    return np.abs(np.fft.rfft(fr * hann_periodic(n_fft), axis=1))


def np_spectral_centroid(y: np.ndarray, sr: int, n_fft: int = N_FFT, hop: int = HOP_LENGTH) -> np.ndarray:
    mag = np_stft_mag(y, n_fft, hop)
    if not len(mag):
        return np.zeros(0)
    freqs = np.linspace(0, sr / 2, n_fft // 2 + 1)
    total = mag.sum(axis=1)
    out = np.zeros(len(mag))
    ok = total > 0
    out[ok] = (mag[ok] * freqs).sum(axis=1) / total[ok]
    return out


def _hz_to_mel(f: np.ndarray | float) -> np.ndarray:
    """Thang mel kiểu Slaney (giống librosa htk=False)."""
    f = np.asarray(f, dtype=np.float64)
    f_sp = 200.0 / 3
    mels = f / f_sp
    min_log_hz, min_log_mel, logstep = 1000.0, 1000.0 / f_sp, np.log(6.4) / 27.0
    return np.where(f >= min_log_hz, min_log_mel + np.log(np.maximum(f, 1e-12) / min_log_hz) / logstep, mels)


def _mel_to_hz(m: np.ndarray) -> np.ndarray:
    m = np.asarray(m, dtype=np.float64)
    f_sp = 200.0 / 3
    freqs = f_sp * m
    min_log_hz, min_log_mel, logstep = 1000.0, 1000.0 / f_sp, np.log(6.4) / 27.0
    return np.where(m >= min_log_mel, min_log_hz * np.exp(logstep * (m - min_log_mel)), freqs)


def mel_filterbank(sr: int, n_fft: int = N_FFT, n_mels: int = N_MELS, fmin: float = 0.0, fmax: float | None = None) -> np.ndarray:
    fmax = sr / 2 if fmax is None else fmax
    fftfreqs = np.linspace(0, sr / 2, n_fft // 2 + 1)
    mel_f = _mel_to_hz(np.linspace(_hz_to_mel(fmin), _hz_to_mel(fmax), n_mels + 2))
    fdiff = np.diff(mel_f)
    ramps = mel_f[:, None] - fftfreqs[None, :]
    weights = np.zeros((n_mels, len(fftfreqs)))
    for i in range(n_mels):
        lower = -ramps[i] / fdiff[i]
        upper = ramps[i + 2] / fdiff[i + 1]
        weights[i] = np.maximum(0, np.minimum(lower, upper))
    enorm = 2.0 / (mel_f[2:n_mels + 2] - mel_f[:n_mels])   # chuẩn hóa Slaney
    return weights * enorm[:, None]


def dct_ortho_matrix(n_in: int, n_out: int) -> np.ndarray:
    k = np.arange(n_out)[:, None]
    n = np.arange(n_in)[None, :]
    d = np.cos(np.pi * k * (2 * n + 1) / (2 * n_in))
    scale = np.where(k == 0, np.sqrt(1.0 / n_in), np.sqrt(2.0 / n_in))
    return d * scale


def np_mfcc(y: np.ndarray, sr: int, n_mfcc: int = N_MFCC, n_fft: int = N_FFT, hop: int = HOP_LENGTH,
            n_mels: int = N_MELS, top_db: float = TOP_DB) -> np.ndarray:
    mag = np_stft_mag(y, n_fft, hop)
    if not len(mag):
        return np.zeros((0, n_mfcc))
    mel = (mag ** 2) @ mel_filterbank(sr, n_fft, n_mels).T
    log_mel = 10.0 * np.log10(np.maximum(1e-10, mel))
    log_mel = np.maximum(log_mel, log_mel.max() - top_db)
    return log_mel @ dct_ortho_matrix(n_mels, n_mfcc).T


def np_vad(rms: np.ndarray, margin_db: float = VAD_MARGIN_DB, min_db: float = VAD_MIN_DB,
           percentile: float = VAD_PERCENTILE, hangover: int = VAD_HANGOVER) -> np.ndarray:
    """VAD theo năng lượng: ngưỡng = max(mức nhiễu nền + margin, min_db), có hangover."""
    n = len(rms)
    if n == 0:
        return np.zeros(0, dtype=np.uint8)
    db = 20.0 * np.log10(rms + 1e-10)
    floor_db = np.sort(db)[int(np.floor(percentile * (n - 1)))]
    thr = max(floor_db + margin_db, min_db)
    raw = db > thr
    out = raw.copy()
    count = 0
    for i in range(n):
        if raw[i]:
            count = hangover
        elif count > 0:
            out[i] = True
            count -= 1
    return out.astype(np.uint8)


# =============================================================================
# Ba backend
# =============================================================================
class _NumpyBackend:
    name = "numpy"

    def compute(self, y: np.ndarray, sr: int) -> dict:
        rms = np_rms(y)
        return {
            "rms": rms,
            "zcr": np_zcr(y),
            "centroid": np_spectral_centroid(y, sr),
            "mfcc": np_mfcc(y, sr),
            "vad": np_vad(rms),
        }


class _LibrosaBackend:
    name = "librosa"

    def __init__(self) -> None:
        import librosa  # noqa: F401 – kiểm tra có cài không
        self.librosa = librosa

    def compute(self, y: np.ndarray, sr: int) -> dict:
        L = self.librosa
        rms = L.feature.rms(y=y, frame_length=FRAME_LENGTH, hop_length=HOP_LENGTH, center=False)[0]
        return {
            "rms": rms.astype(np.float64),
            "zcr": L.feature.zero_crossing_rate(y, frame_length=FRAME_LENGTH, hop_length=HOP_LENGTH, center=False)[0],
            "centroid": L.feature.spectral_centroid(y=y, sr=sr, n_fft=N_FFT, hop_length=HOP_LENGTH, center=False)[0],
            "mfcc": L.feature.mfcc(y=y, sr=sr, n_mfcc=N_MFCC, n_fft=N_FFT, hop_length=HOP_LENGTH,
                                   n_mels=N_MELS, center=False).T,
            "vad": np_vad(rms.astype(np.float64)),
        }


class _CppBackend:
    name = "cpp"

    def __init__(self) -> None:
        import audio_core   # module C++ build bằng cpp_audio/build.ps1 (file .pyd nằm trong ai_service/)
        self.m = audio_core
        log.info("audio_core C++ phiên bản %s", audio_core.version())

    def compute(self, y: np.ndarray, sr: int) -> dict:
        d = self.m.compute_all(
            np.ascontiguousarray(y, dtype=np.float32), sr,
            frame_length=FRAME_LENGTH, hop_length=HOP_LENGTH, n_fft=N_FFT, n_mels=N_MELS, n_mfcc=N_MFCC,
            top_db=TOP_DB, vad_margin_db=VAD_MARGIN_DB, vad_min_db=VAD_MIN_DB,
            vad_percentile=VAD_PERCENTILE, vad_hangover=VAD_HANGOVER,
        )
        return {k: np.asarray(d[k]) for k in ("rms", "zcr", "centroid", "mfcc", "vad")}


def _make_backend(name: str):
    if name == "cpp":
        return _CppBackend()
    if name == "librosa":
        return _LibrosaBackend()
    return _NumpyBackend()


# =============================================================================
# Cao độ (F0)
# =============================================================================
def estimate_f0(y: np.ndarray, sr: int, vad: np.ndarray) -> np.ndarray:
    """F0 của các khung có tiếng nói. Dùng librosa.yin nếu có, không thì tự tương quan."""
    f0 = None
    try:
        import librosa
        if len(y) >= 1024:
            f0 = librosa.yin(y.astype(np.float32), fmin=F0_MIN, fmax=F0_MAX, sr=sr,
                             frame_length=1024, hop_length=HOP_LENGTH, center=False)
    except ImportError:
        f0 = None
    if f0 is None:
        fr = frame_signal(y, 1024, HOP_LENGTH)
        f0 = np.zeros(len(fr))
        lag_min, lag_max = int(sr / F0_MAX), int(sr / F0_MIN)
        for i in range(0, len(fr), 2):                  # mỗi 2 khung cho nhanh
            if i >= len(vad) or not vad[i]:
                continue
            x = fr[i] - fr[i].mean()
            spec = np.fft.rfft(x, 2048)
            ac = np.fft.irfft(np.abs(spec) ** 2)[:1024]
            if ac[0] <= 0:
                continue
            lag = lag_min + int(np.argmax(ac[lag_min:lag_max]))
            if ac[lag] / ac[0] > 0.3:
                f0[i] = sr / lag
    n = min(len(f0), len(vad))
    voiced = f0[:n][vad[:n].astype(bool)]
    return voiced[(voiced > F0_MIN * 1.05) & (voiced < F0_MAX * 0.97)]


# =============================================================================
# Kết quả và bộ phân tích
# =============================================================================
@dataclass
class AudioResult:
    audio_score: int = 0
    reasons: list[dict] = field(default_factory=list)
    is_synthetic_suspected: bool = False
    speech_ratio: float = 0.0
    evaluated: bool = False          # đủ tiếng nói để đánh giá giọng hay chưa
    features: dict = field(default_factory=dict)
    backend: str = "numpy"


class AudioAnalyzer:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.backend = None
        self.fallback_reason: str | None = None
        order = {"auto": ["cpp", "librosa", "numpy"], "cpp": ["cpp", "librosa", "numpy"],
                 "librosa": ["librosa", "numpy"], "numpy": ["numpy"]}.get(settings.audio_backend, ["cpp", "librosa", "numpy"])
        errors = []
        for name in order:
            try:
                self.backend = _make_backend(name)
                break
            except Exception as exc:  # noqa: BLE001 – thiếu module/DLL -> thử backend tiếp theo
                errors.append(f"{name}: {exc}")
        if errors:
            self.fallback_reason = "; ".join(errors)
            log.warning("Backend âm thanh dự phòng (%s). Lý do: %s", self.backend.name, self.fallback_reason)
        log.info("Backend đặc trưng âm thanh: %s", self.backend.name)

    @property
    def backend_name(self) -> str:
        return self.backend.name

    def _compute_raw(self, y: np.ndarray, sr: int) -> dict:
        try:
            return self.backend.compute(y, sr)
        except Exception as exc:  # noqa: BLE001 – C++ lỗi lúc chạy -> chuyển backend ngay
            failed = self.backend.name
            if failed == "numpy":
                raise
            try:
                self.backend = _LibrosaBackend() if failed == "cpp" else _NumpyBackend()
            except Exception:  # noqa: BLE001
                self.backend = _NumpyBackend()
            self.fallback_reason = f"{failed} lỗi khi chạy: {exc}"
            log.error("Backend %s lỗi, chuyển sang %s: %s", failed, self.backend.name, exc)
            return self.backend.compute(y, sr)

    def features(self, y: np.ndarray, sr: int) -> dict:
        y = np.asarray(y, dtype=np.float32)
        if len(y) < 1024:
            y = np.pad(y, (0, 1024 - len(y)))
        raw = self._compute_raw(y, sr)
        vad = np.asarray(raw["vad"]).astype(bool)
        mfcc = np.asarray(raw["mfcc"])
        n = min(len(vad), len(mfcc))
        speech_mfcc = mfcc[:n][vad[:n]]
        mfcc_delta_std = None
        if len(speech_mfcc) >= 10:
            mfcc_delta_std = float(np.mean(np.std(np.diff(speech_mfcc[:, 1:], axis=0), axis=0)))
        peaks = np.abs(frame_signal(y, FRAME_LENGTH, HOP_LENGTH)).max(axis=1) if len(y) >= FRAME_LENGTH else np.zeros(1)
        f0 = estimate_f0(y, sr, vad)
        f0_std_st = None
        f0_median = None
        if len(f0) >= 30:
            f0_median = float(np.median(f0))
            f0_std_st = float(np.std(12.0 * np.log2(f0 / f0_median)))
        centroid = np.asarray(raw["centroid"])
        return {
            "duration_s": round(len(y) / sr, 2),
            "speech_ratio": float(vad.mean()) if len(vad) else 0.0,
            "rms_mean": float(np.mean(raw["rms"])) if len(raw["rms"]) else 0.0,
            "zcr_mean": float(np.mean(raw["zcr"])) if len(raw["zcr"]) else 0.0,
            "centroid_mean": float(np.mean(centroid[:n][vad[:n]])) if vad[:n].any() else 0.0,
            "mfcc_delta_std": mfcc_delta_std,
            "f0_median": f0_median,
            "f0_std_semitones": f0_std_st,
            "voiced_frames": int(len(f0)),
            "digital_silence_ratio": float(np.mean(peaks < 1e-4)),
            "clipping_ratio": float(np.mean(np.abs(y) >= 0.99)),
            "backend": self.backend.name,
        }

    def assess(self, f: dict) -> AudioResult:
        s = self.settings
        res = AudioResult(speech_ratio=f["speech_ratio"], features=f, backend=f["backend"])
        if f["speech_ratio"] < 0.15 or f["voiced_frames"] < 30:
            return res                     # không đủ tiếng nói để đánh giá giọng
        res.evaluated = True
        score = 0
        flags = 0
        if f["f0_std_semitones"] is not None and f["f0_std_semitones"] < s.audio_f0_std_min:
            score += 30
            flags += 1
            res.reasons.append({"code": "PROSODY_FLAT", "source": "audio", "weight": 30,
                                "detail": f"Ngữ điệu đều bất thường (độ biến thiên cao độ {f['f0_std_semitones']:.1f} bán cung)"})
        if f["digital_silence_ratio"] > s.audio_digital_silence_max:
            score += 25
            flags += 1
            res.reasons.append({"code": "DIGITAL_SILENCE", "source": "audio", "weight": 25,
                                "detail": f"Có khoảng lặng 'số' tuyệt đối ({f['digital_silence_ratio']:.0%} khung) – hay gặp ở âm thanh tổng hợp/chỉnh sửa"})
        if f["mfcc_delta_std"] is not None and f["mfcc_delta_std"] < s.audio_mfcc_delta_min:
            score += 20
            flags += 1
            res.reasons.append({"code": "SPECTRAL_TOO_SMOOTH", "source": "audio", "weight": 20,
                                "detail": "Phổ giọng biến đổi quá mượt so với giọng nói tự nhiên"})
        if f["clipping_ratio"] > 0.01:
            res.reasons.append({"code": "AUDIO_CLIPPING", "source": "audio", "weight": 0,
                                "detail": "Âm thanh bị méo (clipping) – chất lượng thấp, độ tin cậy giảm"})
        res.is_synthetic_suspected = flags >= 2
        if res.is_synthetic_suspected:
            score += 15
        res.audio_score = int(min(100, score))
        return res

    def analyze(self, y: np.ndarray, sr: int) -> AudioResult:
        return self.assess(self.features(y, sr))
