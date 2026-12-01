// =============================================================================
// selftest.cpp – Kiểm thử C++ thuần (không cần Python) cho audio_core.
// Dùng tín hiệu biết trước đáp án: sóng sin 440 Hz biên độ 0.5.
//   RMS ≈ 0.5/√2 ≈ 0.3536 ; ZCR ≈ 2*440/16000 = 0.055 ; centroid ≈ 440 Hz
//   VAD: nửa đầu im lặng -> 0, nửa sau có sóng -> 1
// Build cùng CMake (target audio_core_selftest) hoặc:
//   g++ -std=c++17 -O2 -Iinclude src/features.cpp src/vad.cpp src/mfcc.cpp tests/selftest.cpp -o selftest
// =============================================================================
#include <cmath>
#include <cstdio>
#include <vector>

#include "audio_core.h"

static int failures = 0;

static void check(bool ok, const char* name, double got, double expect) {
    std::printf("[%s] %-38s got=%.5f expect~%.5f\n", ok ? " OK " : "FAIL", name, got, expect);
    if (!ok) ++failures;
}

int main() {
    const int sr = 16000;
    const double pi = 3.14159265358979323846;
    std::vector<float> sine(sr);
    for (int i = 0; i < sr; ++i) sine[i] = static_cast<float>(0.5 * std::sin(2 * pi * 440.0 * i / sr));

    auto rms = audio_core::frame_rms(sine.data(), sine.size(), 512, 160);
    check(std::fabs(rms[10] - 0.5 / std::sqrt(2.0)) < 0.01, "RMS sin 440Hz", rms[10], 0.5 / std::sqrt(2.0));

    auto zcr = audio_core::frame_zcr(sine.data(), sine.size(), 512, 160);
    check(std::fabs(zcr[10] - 0.055) < 0.006, "ZCR sin 440Hz", zcr[10], 0.055);

    auto cen = audio_core::spectral_centroid(sine.data(), sine.size(), sr, 512, 160);
    check(std::fabs(cen[10] - 440.0) < 60.0, "Spectral centroid sin 440Hz", cen[10], 440.0);

    std::size_t frames = 0;
    audio_core::MfccConfig mcfg;
    auto mf = audio_core::mfcc(sine.data(), sine.size(), sr, mcfg, &frames);
    const std::size_t expect_frames = audio_core::num_frames(sine.size(), 512, 160);
    check(frames == expect_frames && mf.size() == frames * 13, "MFCC shape (frames x 13)",
          static_cast<double>(frames), static_cast<double>(expect_frames));
    bool finite = true;
    for (double v : mf) finite = finite && std::isfinite(v);
    check(finite, "MFCC finite values", finite ? 1 : 0, 1);

    // Nửa đầu im lặng (nhiễu rất nhỏ), nửa sau là sóng sin
    std::vector<float> mixed(2 * sr, 0.0f);
    for (int i = 0; i < sr; ++i) mixed[i] = static_cast<float>(1e-4 * std::sin(2 * pi * 50.0 * i / sr));
    for (int i = 0; i < sr; ++i) mixed[sr + i] = sine[i];
    audio_core::VadConfig vcfg;
    auto vad = audio_core::vad_energy(mixed.data(), mixed.size(), vcfg);
    double first = 0, second = 0;
    const std::size_t half = vad.size() / 2;
    for (std::size_t i = 0; i < half - 10; ++i) first += vad[i];
    for (std::size_t i = half + 10; i < vad.size(); ++i) second += vad[i];
    first /= static_cast<double>(half - 10);
    second /= static_cast<double>(vad.size() - half - 10);
    check(first < 0.05, "VAD silent half -> speech ratio ~0", first, 0.0);
    check(second > 0.95, "VAD sine half -> speech ratio ~1", second, 1.0);

    // Tín hiệu ngắn hơn 1 khung -> 0 khung, không lỗi
    std::vector<float> tiny(100, 0.1f);
    check(audio_core::frame_rms(tiny.data(), tiny.size(), 512, 160).empty(), "Short input -> 0 frames", 0, 0);

    std::printf("\n%s (%d loi)\n", failures == 0 ? "TAT CA DAT" : "CO LOI", failures);
    return failures == 0 ? 0 : 1;
}
