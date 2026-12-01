// =============================================================================
// bindings.cpp – Đóng gói audio_core thành module Python bằng pybind11.
// Trong Python:  import audio_core; audio_core.compute_all(y_float32, 16000)
// Tính toán chạy với GIL đã nhả (gil_scoped_release) để không chặn luồng khác.
// =============================================================================
#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>

#include <stdexcept>
#include <utility>
#include <vector>

#include "audio_core.h"

namespace py = pybind11;
using FloatArray = py::array_t<float, py::array::c_style | py::array::forcecast>;

namespace {

// Lấy con trỏ + độ dài của mảng 1 chiều
std::pair<const float*, std::size_t> view_1d(const FloatArray& a) {
    if (a.ndim() != 1) throw std::invalid_argument("audio must be a 1-D (mono) array");
    return {a.data(), static_cast<std::size_t>(a.shape(0))};
}

// Chuyển std::vector sang numpy mà không sao chép (numpy giữ quyền sở hữu qua capsule)
template <typename T>
py::array_t<T> to_numpy(std::vector<T>&& v) {
    auto* heap = new std::vector<T>(std::move(v));
    py::capsule owner(heap, [](void* p) { delete reinterpret_cast<std::vector<T>*>(p); });
    return py::array_t<T>({static_cast<py::ssize_t>(heap->size())}, {static_cast<py::ssize_t>(sizeof(T))},
                          heap->data(), owner);
}

py::array_t<double> to_numpy_2d(std::vector<double>&& v, std::size_t rows, std::size_t cols) {
    auto* heap = new std::vector<double>(std::move(v));
    py::capsule owner(heap, [](void* p) { delete reinterpret_cast<std::vector<double>*>(p); });
    return py::array_t<double>({static_cast<py::ssize_t>(rows), static_cast<py::ssize_t>(cols)},
                               {static_cast<py::ssize_t>(cols * sizeof(double)), static_cast<py::ssize_t>(sizeof(double))},
                               heap->data(), owner);
}

}  // namespace

PYBIND11_MODULE(audio_core, m) {
    m.doc() = "VishGuard audio_core: VAD nang luong, RMS, ZCR, spectral centroid, MFCC (C++17)";

    m.def("version", []() { return std::string(audio_core::kVersion); });

    m.def(
        "frame_rms",
        [](const FloatArray& y, int frame_length, int hop_length) {
            auto [p, n] = view_1d(y);
            std::vector<double> out;
            {
                py::gil_scoped_release release;
                out = audio_core::frame_rms(p, n, frame_length, hop_length);
            }
            return to_numpy(std::move(out));
        },
        py::arg("y"), py::arg("frame_length") = 512, py::arg("hop_length") = 160);

    m.def(
        "frame_zcr",
        [](const FloatArray& y, int frame_length, int hop_length) {
            auto [p, n] = view_1d(y);
            std::vector<double> out;
            {
                py::gil_scoped_release release;
                out = audio_core::frame_zcr(p, n, frame_length, hop_length);
            }
            return to_numpy(std::move(out));
        },
        py::arg("y"), py::arg("frame_length") = 512, py::arg("hop_length") = 160);

    m.def(
        "spectral_centroid",
        [](const FloatArray& y, int sample_rate, int n_fft, int hop_length) {
            auto [p, n] = view_1d(y);
            std::vector<double> out;
            {
                py::gil_scoped_release release;
                out = audio_core::spectral_centroid(p, n, sample_rate, n_fft, hop_length);
            }
            return to_numpy(std::move(out));
        },
        py::arg("y"), py::arg("sample_rate"), py::arg("n_fft") = 512, py::arg("hop_length") = 160);

    m.def(
        "vad_energy",
        [](const FloatArray& y, int frame_length, int hop_length, double margin_db, double min_db,
           double percentile, int hangover_frames) {
            auto [p, n] = view_1d(y);
            audio_core::VadConfig cfg{frame_length, hop_length, margin_db, min_db, percentile, hangover_frames};
            std::vector<std::uint8_t> out;
            {
                py::gil_scoped_release release;
                out = audio_core::vad_energy(p, n, cfg);
            }
            return to_numpy(std::move(out));
        },
        py::arg("y"), py::arg("frame_length") = 512, py::arg("hop_length") = 160, py::arg("margin_db") = 10.0,
        py::arg("min_db") = -50.0, py::arg("percentile") = 0.10, py::arg("hangover_frames") = 8);

    m.def(
        "mfcc",
        [](const FloatArray& y, int sample_rate, int n_mfcc, int n_fft, int hop_length, int n_mels, double top_db) {
            auto [p, n] = view_1d(y);
            audio_core::MfccConfig cfg;
            cfg.n_fft = n_fft;
            cfg.hop_length = hop_length;
            cfg.n_mels = n_mels;
            cfg.n_mfcc = n_mfcc;
            cfg.top_db = top_db;
            std::size_t frames = 0;
            std::vector<double> out;
            {
                py::gil_scoped_release release;
                out = audio_core::mfcc(p, n, sample_rate, cfg, &frames);
            }
            return to_numpy_2d(std::move(out), frames, static_cast<std::size_t>(n_mfcc));
        },
        py::arg("y"), py::arg("sample_rate"), py::arg("n_mfcc") = 13, py::arg("n_fft") = 512,
        py::arg("hop_length") = 160, py::arg("n_mels") = 26, py::arg("top_db") = 80.0);

    // Tính tất cả trong một lần gọi (ít lần qua lại Python <-> C++ hơn)
    m.def(
        "compute_all",
        [](const FloatArray& y, int sample_rate, int frame_length, int hop_length, int n_fft, int n_mels, int n_mfcc,
           double top_db, double vad_margin_db, double vad_min_db, double vad_percentile, int vad_hangover) {
            auto [p, n] = view_1d(y);
            audio_core::VadConfig vcfg{frame_length, hop_length, vad_margin_db, vad_min_db, vad_percentile, vad_hangover};
            audio_core::MfccConfig mcfg;
            mcfg.n_fft = n_fft;
            mcfg.hop_length = hop_length;
            mcfg.n_mels = n_mels;
            mcfg.n_mfcc = n_mfcc;
            mcfg.top_db = top_db;
            std::vector<double> rms, zcr, centroid, mf;
            std::vector<std::uint8_t> vad;
            std::size_t frames = 0;
            {
                py::gil_scoped_release release;
                rms = audio_core::frame_rms(p, n, frame_length, hop_length);
                zcr = audio_core::frame_zcr(p, n, frame_length, hop_length);
                centroid = audio_core::spectral_centroid(p, n, sample_rate, n_fft, hop_length);
                vad = audio_core::vad_energy(p, n, vcfg);
                mf = audio_core::mfcc(p, n, sample_rate, mcfg, &frames);
            }
            py::dict d;
            d["rms"] = to_numpy(std::move(rms));
            d["zcr"] = to_numpy(std::move(zcr));
            d["centroid"] = to_numpy(std::move(centroid));
            d["vad"] = to_numpy(std::move(vad));
            d["mfcc"] = to_numpy_2d(std::move(mf), frames, static_cast<std::size_t>(n_mfcc));
            return d;
        },
        py::arg("y"), py::arg("sample_rate"), py::arg("frame_length") = 512, py::arg("hop_length") = 160,
        py::arg("n_fft") = 512, py::arg("n_mels") = 26, py::arg("n_mfcc") = 13, py::arg("top_db") = 80.0,
        py::arg("vad_margin_db") = 10.0, py::arg("vad_min_db") = -50.0, py::arg("vad_percentile") = 0.10,
        py::arg("vad_hangover") = 8);
}
