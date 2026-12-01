# =============================================================================
# build.ps1 – Build module C++ audio_core cho Python (pybind11 + CMake).
#
# Chạy từ thư mục gốc dự án:
#   powershell -ExecutionPolicy Bypass -File cpp_audio\build.ps1
# Tham số:
#   -Python  <đường dẫn python.exe>   (mặc định: ai_service\.venv\Scripts\python.exe)
#   -Compiler auto|msvc|mingw         (mặc định auto: ưu tiên MSVC, không có thì MinGW)
#   -Clean                            (xóa thư mục build cũ)
#
# Build lỗi cũng KHÔNG SAO: dịch vụ AI tự dùng Librosa (quy tắc kiến trúc số 3).
# =============================================================================
param(
    [string]$Python = '',
    [ValidateSet('auto', 'msvc', 'mingw')][string]$Compiler = 'auto',
    [switch]$Clean
)
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$root = Split-Path -Parent $here
$aiDir = Join-Path $root 'ai_service'

function Assert-Ok([string]$step) {
    if ($LASTEXITCODE -ne 0) { throw "Bước '$step' thất bại (mã $LASTEXITCODE). Hệ thống vẫn chạy được bằng Librosa." }
}

# 1) Python của venv (phải cùng phiên bản với Python chạy dịch vụ AI)
if (-not $Python) {
    $Python = Join-Path $aiDir '.venv\Scripts\python.exe'
}
if (-not (Test-Path $Python)) {
    throw "Không thấy $Python. Hãy tạo venv trước: py -3.13 -m venv ai_service\.venv"
}
Write-Host "Python: $Python" -ForegroundColor Cyan

# 2) Công cụ build cài qua pip (không cần cài CMake riêng)
& $Python -m pip install --disable-pip-version-check -q pybind11 cmake ninja
Assert-Ok 'pip install pybind11 cmake ninja'
$scripts = Split-Path -Parent $Python
$cmake = Join-Path $scripts 'cmake.exe'
if (-not (Test-Path $cmake)) { $cmake = 'cmake' }
$ninja = Join-Path $scripts 'ninja.exe'

# 3) Tìm trình biên dịch
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
$msvcPath = $null
if (Test-Path $vswhere) {
    $msvcPath = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
}
$gpp = (Get-Command g++ -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if (-not $gpp -and (Test-Path 'C:\msys64\ucrt64\bin\g++.exe')) { $gpp = 'C:\msys64\ucrt64\bin\g++.exe' }

if ($Compiler -eq 'auto') {
    if ($msvcPath) { $Compiler = 'msvc' }
    elseif ($gpp) { $Compiler = 'mingw' }
    else { throw 'Không tìm thấy MSVC (Visual Studio Build Tools) hay MinGW g++. Cài "Desktop development with C++" rồi chạy lại.' }
}
Write-Host "Trình biên dịch: $Compiler" -ForegroundColor Cyan

$build = Join-Path $here "build-$Compiler"
if ($Clean -and (Test-Path $build)) { Remove-Item -Recurse -Force $build }

# 4) Cấu hình + build
if ($Compiler -eq 'msvc') {
    & $cmake -S $here -B $build -A x64 "-DPython_EXECUTABLE=$Python"
    Assert-Ok 'cmake configure (MSVC)'
    & $cmake --build $build --config Release
    Assert-Ok 'cmake build (MSVC)'
} else {
    if (-not $gpp) { throw 'Không thấy g++ (MinGW).' }
    $env:PATH = (Split-Path -Parent $gpp) + ';' + $env:PATH
    & $cmake -S $here -B $build -G Ninja "-DCMAKE_MAKE_PROGRAM=$ninja" "-DCMAKE_CXX_COMPILER=$gpp" -DCMAKE_BUILD_TYPE=Release "-DPython_EXECUTABLE=$Python"
    Assert-Ok 'cmake configure (MinGW)'
    & $cmake --build $build
    Assert-Ok 'cmake build (MinGW)'
}

# 5) Thử import trong Python
Write-Host 'Kiểm tra import audio_core…' -ForegroundColor Cyan
$check = "import sys; sys.path.insert(0, r'$aiDir'); import numpy as np, audio_core; d = audio_core.compute_all(np.zeros(16000, dtype=np.float32), 16000); print('audio_core', audio_core.version(), 'OK, mfcc', d['mfcc'].shape)"
& $Python -c $check
if ($LASTEXITCODE -ne 0) {
    Write-Warning 'Build xong nhưng Python không import được audio_core (có thể Windows Application Control/Smart App Control chặn file .pyd chưa ký, hoặc khác phiên bản Python). Dịch vụ AI sẽ tự dùng Librosa.'
    exit 1
}
Write-Host 'Xong! Khởi động lại AI service, /health sẽ báo audio = cpp.' -ForegroundColor Green
Write-Host 'So sánh với Librosa: .venv\Scripts\python.exe cpp_audio\tests\test_audio_core.py' -ForegroundColor Green
