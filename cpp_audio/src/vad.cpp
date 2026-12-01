// =============================================================================
// vad.cpp – Phát hiện tiếng nói theo năng lượng (Energy-based VAD).
//
// 1. Tính RMS từng khung -> dBFS.
// 2. Ước lượng mức nhiễu nền = phân vị 10% của dB các khung.
// 3. Ngưỡng = max(nhiễu nền + margin_db, min_db).
// 4. Khung có dB > ngưỡng là "có tiếng"; hangover giữ thêm vài khung sau đó
//    để không cắt cụt phụ âm cuối.
// Thuật toán giống hệt np_vad() trong ai_service/audio_features.py.
// =============================================================================
#include "audio_core.h"

#include <algorithm>
#include <cmath>

namespace audio_core {

std::vector<std::uint8_t> vad_energy(const float* x, std::size_t n, const VadConfig& cfg) {
    const std::vector<double> rms = frame_rms(x, n, cfg.frame_length, cfg.hop_length);
    const std::size_t nf = rms.size();
    std::vector<std::uint8_t> out(nf, 0);
    if (nf == 0) return out;

    std::vector<double> db(nf);
    for (std::size_t i = 0; i < nf; ++i) db[i] = 20.0 * std::log10(rms[i] + 1e-10);

    std::vector<double> sorted = db;
    std::sort(sorted.begin(), sorted.end());
    const auto idx = static_cast<std::size_t>(std::floor(cfg.percentile * static_cast<double>(nf - 1)));
    const double floor_db = sorted[std::min(idx, nf - 1)];
    const double threshold = std::max(floor_db + cfg.margin_db, cfg.min_db);

    int hang = 0;
    for (std::size_t i = 0; i < nf; ++i) {
        if (db[i] > threshold) {
            out[i] = 1;
            hang = cfg.hangover_frames;
        } else if (hang > 0) {
            out[i] = 1;
            --hang;
        }
    }
    return out;
}

}  // namespace audio_core
