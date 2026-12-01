// =============================================================================
// features.cpp – Chia khung, RMS, zero-crossing rate, FFT, STFT, spectral centroid.
// =============================================================================
#include "audio_core.h"

#include <cmath>
#include <stdexcept>

namespace audio_core {

namespace {
constexpr double kPi = 3.14159265358979323846;

void check_frame_args(int frame_length, int hop_length) {
    if (frame_length <= 0 || hop_length <= 0) {
        throw std::invalid_argument("frame_length and hop_length must be > 0");
    }
}
}  // namespace

std::size_t num_frames(std::size_t n_samples, int frame_length, int hop_length) {
    check_frame_args(frame_length, hop_length);
    const auto fl = static_cast<std::size_t>(frame_length);
    if (n_samples < fl) return 0;
    return 1 + (n_samples - fl) / static_cast<std::size_t>(hop_length);
}

// RMS = căn bậc hai trung bình bình phương trong mỗi khung (không áp cửa sổ, giống librosa)
std::vector<double> frame_rms(const float* x, std::size_t n, int frame_length, int hop_length) {
    const std::size_t nf = num_frames(n, frame_length, hop_length);
    std::vector<double> out(nf, 0.0);
    for (std::size_t f = 0; f < nf; ++f) {
        const float* p = x + f * static_cast<std::size_t>(hop_length);
        double sum = 0.0;
        for (int i = 0; i < frame_length; ++i) {
            const double v = p[i];
            sum += v * v;
        }
        out[f] = std::sqrt(sum / frame_length);
    }
    return out;
}

// ZCR = số lần đổi dấu / độ dài khung. Giá trị |x| <= 1e-10 coi là 0 (dấu dương)
std::vector<double> frame_zcr(const float* x, std::size_t n, int frame_length, int hop_length) {
    const std::size_t nf = num_frames(n, frame_length, hop_length);
    std::vector<double> out(nf, 0.0);
    auto negative = [](float v) {
        return !(std::fabs(static_cast<double>(v)) <= 1e-10) && std::signbit(v);
    };
    for (std::size_t f = 0; f < nf; ++f) {
        const float* p = x + f * static_cast<std::size_t>(hop_length);
        int count = 0;
        bool prev = negative(p[0]);
        for (int i = 1; i < frame_length; ++i) {
            const bool cur = negative(p[i]);
            if (cur != prev) ++count;
            prev = cur;
        }
        out[f] = static_cast<double>(count) / frame_length;
    }
    return out;
}

namespace detail {

bool is_power_of_two(int n) { return n > 0 && (n & (n - 1)) == 0; }

// Cửa sổ Hann tuần hoàn (periodic) – giống scipy.signal.get_window('hann', N, fftbins=True)
std::vector<double> hann_periodic(int n) {
    std::vector<double> w(static_cast<std::size_t>(n));
    for (int i = 0; i < n; ++i) w[static_cast<std::size_t>(i)] = 0.5 - 0.5 * std::cos(2.0 * kPi * i / n);
    return w;
}

// FFT Cooley–Tukey lặp, radix-2, tại chỗ
void fft_inplace(std::vector<std::complex<double>>& a) {
    const std::size_t n = a.size();
    if (n <= 1) return;
    // Đảo bit
    for (std::size_t i = 1, j = 0; i < n; ++i) {
        std::size_t bit = n >> 1;
        for (; j & bit; bit >>= 1) j ^= bit;
        j ^= bit;
        if (i < j) std::swap(a[i], a[j]);
    }
    for (std::size_t len = 2; len <= n; len <<= 1) {
        const double ang = -2.0 * kPi / static_cast<double>(len);
        const std::complex<double> wlen(std::cos(ang), std::sin(ang));
        for (std::size_t i = 0; i < n; i += len) {
            std::complex<double> w(1.0, 0.0);
            for (std::size_t k = 0; k < len / 2; ++k) {
                const std::complex<double> u = a[i + k];
                const std::complex<double> v = a[i + k + len / 2] * w;
                a[i + k] = u + v;
                a[i + k + len / 2] = u - v;
                w *= wlen;
            }
        }
    }
}

std::vector<double> stft_spectrum(const float* x, std::size_t n, int n_fft, int hop_length, bool magnitude,
                                  std::size_t* out_frames) {
    if (!is_power_of_two(n_fft)) throw std::invalid_argument("n_fft must be a power of two");
    const std::size_t nf = num_frames(n, n_fft, hop_length);
    const std::size_t bins = static_cast<std::size_t>(n_fft / 2 + 1);
    const std::vector<double> win = hann_periodic(n_fft);
    std::vector<double> out(nf * bins, 0.0);
    std::vector<std::complex<double>> buf(static_cast<std::size_t>(n_fft));
    for (std::size_t f = 0; f < nf; ++f) {
        const float* p = x + f * static_cast<std::size_t>(hop_length);
        for (int i = 0; i < n_fft; ++i) {
            buf[static_cast<std::size_t>(i)] = std::complex<double>(p[i] * win[static_cast<std::size_t>(i)], 0.0);
        }
        fft_inplace(buf);
        double* row = &out[f * bins];
        for (std::size_t k = 0; k < bins; ++k) {
            const double re = buf[k].real();
            const double im = buf[k].imag();
            const double pw = re * re + im * im;
            row[k] = magnitude ? std::sqrt(pw) : pw;
        }
    }
    if (out_frames) *out_frames = nf;
    return out;
}

}  // namespace detail

// Trọng tâm phổ = tổng(f * |X|) / tổng(|X|); khung im lặng -> 0
std::vector<double> spectral_centroid(const float* x, std::size_t n, int sample_rate, int n_fft, int hop_length) {
    std::size_t nf = 0;
    const std::vector<double> mag = detail::stft_spectrum(x, n, n_fft, hop_length, true, &nf);
    const std::size_t bins = static_cast<std::size_t>(n_fft / 2 + 1);
    std::vector<double> out(nf, 0.0);
    for (std::size_t f = 0; f < nf; ++f) {
        const double* row = &mag[f * bins];
        double num = 0.0, den = 0.0;
        for (std::size_t k = 0; k < bins; ++k) {
            const double freq = static_cast<double>(k) * sample_rate / n_fft;
            num += freq * row[k];
            den += row[k];
        }
        out[f] = den > 0.0 ? num / den : 0.0;
    }
    return out;
}

}  // namespace audio_core
