@echo off
rem =====================================================================
rem  2_CHAY.bat - CHAY VishGuard (moi lan dung)
rem  Kiem tra Apache + MySQL, mo trang web, roi chay dich vu AI Python.
rem  GIU CUA SO NAY MO trong luc dung. Dong cua so = tat AI
rem  (web van chay, tu chuyen sang che do luat tu khoa).
rem =====================================================================
setlocal EnableExtensions
cd /d "%~dp0"
title VishGuard - Dich vu AI (dong cua so nay = tat AI)
set "XAMPP=C:\xampp"
set "VENV_PY=%~dp0ai_service\.venv\Scripts\python.exe"

echo ============================================================
echo   VishGuard - CHAY HE THONG
echo ============================================================
echo.

if not exist "web\includes\config.local.php" (
  echo [!] Chua cai dat. Hay bam dup 1_CAI_DAT.bat truoc.
  pause
  exit /b 1
)

rem --- 1. Apache + MySQL cua XAMPP ---
call :port_open 3306
set "MYSQL_OK=%errorlevel%"
call :port_open 80
set "APACHE_OK=%errorlevel%"
if not "%MYSQL_OK%%APACHE_OK%"=="00" (
  echo [!] Apache hoac MySQL chua bat. Dang mo XAMPP Control Panel...
  echo     Bam Start o dong Apache va MySQL, doi chu chuyen xanh,
  echo     roi quay lai cua so nay bam phim bat ky.
  if exist "%XAMPP%\xampp-control.exe" start "" "%XAMPP%\xampp-control.exe"
  pause
)

rem --- 2. Mo trinh duyet ---
echo Mo trang web: http://localhost/vishing/   - dung Chrome hoac Edge
start "" "http://localhost/vishing/"

rem --- 3. Dich vu AI Python ---
if not exist "%VENV_PY%" (
  echo.
  echo [!] Chua cai tang AI Python - web van chay o CHE DO LUAT TU KHOA.
  echo     Muon co AI thi bam 1_CAI_DAT.bat.
  echo.
  pause
  exit /b 0
)
echo.
echo Dang khoi dong dich vu AI tai http://127.0.0.1:8000 ...
echo  - Lan dau se tai mo hinh Whisper khoang 480 MB, cho vai phut.
echo  - Thay dong "Application startup complete" la AI da san sang.
echo  - GIU CUA SO NAY MO. Muon tat AI: bam Ctrl+C hoac dong cua so.
echo.
cd /d "%~dp0ai_service"
"%VENV_PY%" -m uvicorn main:app --host 127.0.0.1 --port 8000
echo.
echo Dich vu AI da dung.
pause
exit /b

rem --- Ham: kiem tra cong %1 co dang mo khong (0 = co) ---
:port_open
powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort %1 -State Listen -ErrorAction SilentlyContinue) { exit 0 } else { exit 1 }"
exit /b %errorlevel%
