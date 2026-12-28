@echo off
rem =====================================================================
rem  4_KIEM_TRA.bat - Chay unit test loi va danh gia tren tap kiem thu
rem  rieng. Ket qua danh gia ghi vao data\eval_report.md.
rem =====================================================================
setlocal EnableExtensions
cd /d "%~dp0"
title VishGuard - Kiem tra
set "PY=py -3"
if exist "ai_service\.venv\Scripts\python.exe" set "PY=ai_service\.venv\Scripts\python.exe"

echo [1/2] Unit test loi: token, che thong tin ca nhan, bo luat, fusion...
%PY% -m unittest discover -s ai_service/tests
echo.
echo [2/2] Danh gia precision / recall / bao nham tren data\test_separate...
%PY% scripts\evaluate.py
echo.
echo Ket qua chi tiet: data\eval_report.md
pause
