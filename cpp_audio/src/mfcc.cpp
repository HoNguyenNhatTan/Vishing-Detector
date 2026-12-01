// =============================================================================
// mfcc.cpp – MFCC cơ bản:
//   |STFT|^2 -> bộ lọc mel (Slaney) -> 10*log10 (cắt top_db) -> DCT-II ortho
// Khớp librosa.feature.mfcc(..., center=False, htk=False, norm='slaney').
// =============================================================================
#include "audio_core.h"

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace audio_core {

namespace {
constexpr double kPi = 3.14159265358979323846;

// Thang mel kiểu Slaney: tuyến tính dưới 1 kHz, logarit phía trên
double hz_to_mel(double f) {
    const double f_sp = 200.0 / 3.0;
    const double min_log_hz = 1000.0;
    const double min_log_mel = min_log_hz / f_sp;
    const double logstep = std::log(6.4) / 27.0;
    if (f >= min_log_hz) return min_log_mel + std::log(f / min_log_hz) / logstep;
    return f / f_sp;
}

double mel_to_hz(double m) {
    const double f_sp = 200.0 / 3.0;
    const double min_log_hz = 1000.0;
    const double min_log_mel = min_log_hz / f_sp;
    const double logstep = std::log(6.4) / 27.0;
    if (m >= min_log_mel) return min_log_hz * std::exp(logstep * (m - min_log_mel));
    return f_sp * m;
}

// Ma trận lọc mel: n_mels x bins (chuẩn hóa diện tích Slaney)
std::vector<double> mel_filterbank(int sr, int n_fft, int n_mels, double fmin, double fmax) {
    const int bins = n_fft / 2 + 1;
    std::vector<double> fftfreqs(static_cast<std::size_t>(bins));
    for (int k = 0; k < bins; ++k) fftfreqs[static_cast<std::size_t>(k)] = static_cast<double>(k) * sr / n_fft;

    const double mmin = hz_to_mel(fmin), mmax = hz_to_mel(fmax);
    std::vector<double> mel_f(static_cast<std::size_t>(n_mels + 2));
    for (int i = 0; i < n_mels + 2; ++i) {
        const double m = mmin + (mmax - mmin) * i / (n_mels + 1);
        mel_f[static_cast<std::size_t>(i)] = mel_to_hz(m);
    }

    std::vector<double> w(static_cast<std::size_t>(n_mels) * bins, 0.0);
    for (int i = 0; i < n_mels; ++i) {
        const double f0 = mel_f[static_cast<std::size_t>(i)];
        const double f1 = mel_f[static_cast<std::size_t>(i + 1)];
        const double f2 = mel_f[static_cast<std::size_t>(i + 2)];
        const double enorm = 2.0 / (f2 - f0);
        for (int k = 0; k < bins; ++k) {
            const double f = fftfreqs[static_cast<std::size_t>(k)];
            const double lower = (f - f0) / (f1 - f0);
            const double upper = (f2 - f) / (f2 - f1);
            const double v = std::max(0.0, std::min(lower, upper));
            w[static_cast<std::size_t>(i) * bins + k] = v * enorm;
        }
    }
    return w;
}
}  // namespace

std::vector<double> mfcc(const float* x, std::size_t n, int sample_rate, const MfccConfig& cfg,
                         std::size_t* out_frames) {
    if (cfg.n_mels <= 0 || cfg.n_mfcc <= 0 || cfg.n_mfcc > cfg.n_mels) {
        throw std::invalid_argument("require 0 < n_mfcc <= n_mels");
    }
    if (sample_rate <= 0) throw std::invalid_argument("sample_rate must be > 0");
    const double fmax = cfg.fmax > 0 ? cfg.fmax : sample_rate / 2.0;

    std::size_t nf = 0;
    const std::vector<double> power = detail::stft_spectrum(x, n, cfg.n_fft, cfg.hop_length, false, &nf);
    if (out_frames) *out_frames = nf;
    std::vector<double> result(nf * static_cast<std::size_t>(cfg.n_mfcc), 0.0);
    if (nf == 0) return result;

    const int bins = cfg.n_fft / 2 + 1;
    const std::vector<double> fb = mel_filterbank(sample_rate, cfg.n_fft, cfg.n_mels, cfg.fmin, fmax);

    // Phổ mel dạng dB
    std::vector<double> logmel(nf * static_cast<std::size_t>(cfg.n_mels));
    double max_db = -1e300;
    for (std::size_t f = 0; f < nf; ++f) {
        const double* row = &power[f * static_cast<std::size_t>(bins)];
        for (int m = 0; m < cfg.n_mels; ++m) {
            const double* wr = &fb[static_cast<std::size_t>(m) * bins];
            double s = 0.0;
            for (int k = 0; k < bins; ++k) s += wr[k] * row[k];
            const double db = 10.0 * std::log10(std::max(1e-10, s));
            logmel[f * static_cast<std::size_t>(cfg.n_mels) + m] = db;
            max_db = std::max(max_db, db);
        }
    }
    // Cắt động: không thấp hơn (max - top_db)
    const double floor_db = max_db - cfg.top_db;
    for (double& v : logmel) v = std::max(v, floor_db);

    // DCT-II chuẩn hóa trực giao, giữ n_mfcc hệ số đầu
    const int N = cfg.n_mels;
    std::vector<double> dct(static_cast<std::size_t>(cfg.n_mfcc) * N);
    for (int k = 0; k < cfg.n_mfcc; ++k) {
        const double scale = k == 0 ? std::sqrt(1.0 / N) : std::sqrt(2.0 / N);
        for (int i = 0; i < N; ++i) {
            dct[static_cast<std::size_t>(k) * N + i] = scale * std::cos(kPi * k * (2.0 * i + 1.0) / (2.0 * N));
        }
    }
    for (std::size_t f = 0; f < nf; ++f) {
        const double* lm = &logmel[f * static_cast<std::size_t>(N)];
        for (int k = 0; k < cfg.n_mfcc; ++k) {
            const double* d = &dct[static_cast<std::size_t>(k) * N];
            double s = 0.0;
            for (int i = 0; i < N; ++i) s += d[i] * lm[i];
            result[f * static_cast<std::size_t>(cfg.n_mfcc) + k] = s;
        }
    }
    return result;
}

}  // namespace audio_core
