@echo off
rem =====================================================================
rem  3_BUILD_CPP_tuy_chon.bat - Build module C++ audio_core (TUY CHON)
rem  Can da chay 1_CAI_DAT.bat. Build loi cung KHONG SAO: he thong tu
rem  dung Librosa thay the.
rem =====================================================================
setlocal EnableExtensions
cd /d "%~dp0"
title VishGuard - Build C++ audio_core
echo Build module C++ audio_core bang CMake + pybind11...
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File cpp_audio\build.ps1
if exist "ai_service\.venv\Scripts\python.exe" (
  echo.
  echo So sanh ket qua C++ voi NumPy/Librosa va do toc do:
  "ai_service\.venv\Scripts\python.exe" cpp_audio\tests\test_audio_core.py
)
echo.
echo Neu thanh cong: tat va bam lai 2_CHAY.bat, trang /health se bao audio = cpp.
pause
