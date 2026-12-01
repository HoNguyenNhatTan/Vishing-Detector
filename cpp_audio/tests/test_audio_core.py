"""
test_audio_core.py – So sánh module C++ audio_core với bản NumPy tham chiếu và
với Librosa, đồng thời đo tốc độ.

Chạy (từ thư mục gốc dự án, dùng python của venv):
  ai_service\\.venv\\Scripts\\python.exe cpp_audio\\tests\\test_audio_core.py

Kỳ vọng:
  - C++ khớp NumPy tham chiếu gần như tuyệt đối (cùng thuật toán).
  - C++ khớp Librosa với sai số nhỏ (Librosa tính bằng float32).
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ai_service"))

import audio_features as af  # noqa: E402  (bản NumPy tham chiếu)

SR = 16000
failures = 0


def report(ok: bool, name: str, detail: str) -> None:
    global failures
    print(f"[{' OK ' if ok else 'FAIL'}] {name:45s} {detail}")
    if not ok:
        failures += 1


def make_signal(seconds: float = 4.0, seed: int = 0) -> np.ndarray:
    """Tín hiệu thử: im lặng + "giọng" tổng hợp (sin biến điệu) + nhiễu nhẹ."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * SR)) / SR
    f0 = 140 + 30 * np.sin(2 * np.pi * 0.7 * t)
    phase = 2 * np.pi * np.cumsum(f0) / SR
    voice = 0.3 * np.sin(phase) + 0.15 * np.sin(2 * phase) + 0.08 * np.sin(3 * phase)
    envelope = (np.sin(2 * np.pi * 2.0 * t) > -0.2).astype(float)
    y = voice * envelope + 0.003 * rng.standard_normal(len(t))
    y[: SR // 2] = 0.001 * rng.standard_normal(SR // 2)      # nửa giây đầu gần như im lặng
    return y.astype(np.float32)


def main() -> int:
    try:
        import audio_core
    except ImportError as exc:
        print(f"Không import được audio_core ({exc}). Hãy chạy cpp_audio\\build.ps1 trước.")
        print("Lưu ý: hệ thống VẪN CHẠY bằng Librosa/NumPy khi thiếu module C++.")
        return 2
    print(f"audio_core phiên bản {audio_core.version()}\n")

    y = make_signal()
    d = audio_core.compute_all(y, SR)

    # 1) C++ vs NumPy tham chiếu
    ref_rms = af.np_rms(y)
    report(np.allclose(d["rms"], ref_rms, atol=1e-7), "RMS: C++ vs NumPy", f"max|Δ|={np.max(np.abs(d['rms'] - ref_rms)):.2e}")
    ref_zcr = af.np_zcr(y)
    report(np.allclose(d["zcr"], ref_zcr, atol=1e-9), "ZCR: C++ vs NumPy", f"max|Δ|={np.max(np.abs(d['zcr'] - ref_zcr)):.2e}")
    ref_cent = af.np_spectral_centroid(y, SR)
    report(np.allclose(d["centroid"], ref_cent, rtol=1e-6, atol=1e-3), "Centroid: C++ vs NumPy",
           f"max|Δ|={np.max(np.abs(d['centroid'] - ref_cent)):.2e} Hz")
    ref_mfcc = af.np_mfcc(y, SR)
    report(d["mfcc"].shape == ref_mfcc.shape and np.allclose(d["mfcc"], ref_mfcc, atol=1e-4), "MFCC: C++ vs NumPy",
           f"shape={d['mfcc'].shape} max|Δ|={np.max(np.abs(d['mfcc'] - ref_mfcc)):.2e}")
    ref_vad = af.np_vad(ref_rms)
    agree = float(np.mean(d["vad"] == ref_vad))
    report(agree >= 0.99, "VAD: C++ vs NumPy", f"trùng {agree:.1%} khung, tỉ lệ có tiếng {d['vad'].mean():.0%}")

    # 2) C++ vs Librosa
    try:
        import librosa
        L_rms = librosa.feature.rms(y=y, frame_length=512, hop_length=160, center=False)[0]
        report(np.allclose(d["rms"], L_rms, atol=1e-5), "RMS: C++ vs Librosa", f"max|Δ|={np.max(np.abs(d['rms'] - L_rms)):.2e}")
        L_zcr = librosa.feature.zero_crossing_rate(y, frame_length=512, hop_length=160, center=False)[0]
        report(np.allclose(d["zcr"], L_zcr, atol=1e-6), "ZCR: C++ vs Librosa", f"max|Δ|={np.max(np.abs(d['zcr'] - L_zcr)):.2e}")
        L_cent = librosa.feature.spectral_centroid(y=y, sr=SR, n_fft=512, hop_length=160, center=False)[0]
        rel = np.max(np.abs(d["centroid"] - L_cent) / np.maximum(L_cent, 1))
        report(rel < 1e-3, "Centroid: C++ vs Librosa", f"sai số tương đối lớn nhất={rel:.2e}")
        L_mfcc = librosa.feature.mfcc(y=y, sr=SR, n_mfcc=13, n_fft=512, hop_length=160, n_mels=26, center=False).T
        corr = np.corrcoef(d["mfcc"].ravel(), L_mfcc.ravel())[0, 1]
        report(corr > 0.999, "MFCC: C++ vs Librosa (tương quan)", f"r={corr:.6f}, max|Δ|={np.max(np.abs(d['mfcc'] - L_mfcc)):.3f}")
    except ImportError:
        print("(bỏ qua so sánh Librosa – chưa cài librosa)")

    # 3) Tốc độ trên 60 giây âm thanh
    long_y = make_signal(60.0, seed=1)
    t0 = time.perf_counter()
    audio_core.compute_all(long_y, SR)
    t_cpp = time.perf_counter() - t0
    t0 = time.perf_counter()
    af._NumpyBackend().compute(long_y, SR)
    t_np = time.perf_counter() - t0
    line = f"C++ {t_cpp * 1000:.0f} ms | NumPy {t_np * 1000:.0f} ms"
    try:
        lb = af._LibrosaBackend()
        lb.compute(long_y[:SR], SR)                    # làm nóng (numba biên dịch lần đầu)
        t0 = time.perf_counter()
        lb.compute(long_y, SR)
        line += f" | Librosa {(time.perf_counter() - t0) * 1000:.0f} ms"
    except ImportError:
        pass
    print(f"\nTốc độ cho 60 giây âm thanh: {line}")

    print(f"\n{'TẤT CẢ ĐẠT' if failures == 0 else f'CÓ {failures} LỖI'}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
