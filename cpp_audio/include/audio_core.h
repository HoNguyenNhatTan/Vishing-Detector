// =============================================================================
// audio_core.h – Thư viện xử lý âm thanh tốc độ cao (C++17) cho VishGuard.
//
// Gồm: VAD theo năng lượng, RMS, zero-crossing rate, spectral centroid, MFCC.
// Thuật toán khớp với librosa (center=False, cửa sổ Hann tuần hoàn, mel kiểu
// Slaney, power_to_db top_db=80, DCT-II ortho) và với bản NumPy trong
// ai_service/audio_features.py để có thể kiểm thử chéo.
// Lõi KHÔNG phụ thuộc Python; bindings.cpp bọc lại bằng pybind11.
// =============================================================================
#pragma once

#include <complex>
#include <cstddef>
#include <cstdint>
#include <vector>

namespace audio_core {

constexpr const char* kVersion = "1.0.0";

struct VadConfig {
    int frame_length = 512;     // mẫu mỗi khung (32 ms @16 kHz)
    int hop_length = 160;       // bước nhảy (10 ms)
    double margin_db = 10.0;    // ngưỡng = mức nhiễu nền + margin
    double min_db = -50.0;      // ngưỡng tối thiểu tuyệt đối (dBFS)
    double percentile = 0.10;   // phân vị dùng ước lượng nhiễu nền
    int hangover_frames = 8;    // giữ trạng thái "có tiếng" thêm vài khung
};

struct MfccConfig {
    int n_fft = 512;
    int hop_length = 160;
    int n_mels = 26;
    int n_mfcc = 13;
    double fmin = 0.0;
    double fmax = -1.0;         // <= 0 nghĩa là sample_rate / 2
    double top_db = 80.0;
};

// Số khung khi không đệm (center=False)
std::size_t num_frames(std::size_t n_samples, int frame_length, int hop_length);

// Đặc trưng theo khung
std::vector<double> frame_rms(const float* x, std::size_t n, int frame_length, int hop_length);
std::vector<double> frame_zcr(const float* x, std::size_t n, int frame_length, int hop_length);
std::vector<double> spectral_centroid(const float* x, std::size_t n, int sample_rate, int n_fft, int hop_length);

// VAD: 1 = có tiếng nói, 0 = im lặng/nhiễu
std::vector<std::uint8_t> vad_energy(const float* x, std::size_t n, const VadConfig& cfg);

// MFCC: kết quả xếp theo hàng (khung) x cột (hệ số); out_frames nhận số khung
std::vector<double> mfcc(const float* x, std::size_t n, int sample_rate, const MfccConfig& cfg,
                         std::size_t* out_frames);

namespace detail {
bool is_power_of_two(int n);
std::vector<double> hann_periodic(int n);
void fft_inplace(std::vector<std::complex<double>>& a);   // radix-2, kích thước lũy thừa của 2
// Phổ STFT (center=False): magnitude=true -> |X|, false -> |X|^2. Kết quả khung x (n_fft/2+1)
std::vector<double> stft_spectrum(const float* x, std::size_t n, int n_fft, int hop_length, bool magnitude,
                                  std::size_t* out_frames);
}  // namespace detail

}  // namespace audio_core
