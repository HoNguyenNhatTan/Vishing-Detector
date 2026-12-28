@echo off
rem =====================================================================
rem  1_CAI_DAT.bat - CAI DAT LAN DAU cho VishGuard (chi can chay 1 lan)
rem  Bam dup vao file nay. Truoc do: mo XAMPP Control Panel, Start
rem  Apache va MySQL.
rem  Lam lan luot: sinh khoa bi mat -> gan web vao XAMPP + import CSDL
rem  -> tao moi truong Python -> cai thu vien -> huan luyen mo hinh.
rem =====================================================================
setlocal EnableExtensions
cd /d "%~dp0"
title VishGuard - Cai dat lan dau
set "XAMPP=C:\xampp"
set "MYSQL=%XAMPP%\mysql\bin\mysql.exe"
set "VENV_PY=ai_service\.venv\Scripts\python.exe"

echo ============================================================
echo   VishGuard - CAI DAT LAN DAU
echo ============================================================
echo.

rem --- 0. Kiem tra cong cu can co ---
if not exist "%MYSQL%" (
  echo [LOI] Khong thay XAMPP tai %XAMPP%. Cai XAMPP hoac sua dong "set XAMPP=" trong file nay.
  goto :end
)
where py >nul 2>&1 || (
  echo [LOI] Khong thay lenh "py". Cai Python 3.10 - 3.13 tu python.org, nho tick "py launcher".
  goto :end
)
set "PYL=py -3.13"
py -3.13 -c "import sys" >nul 2>&1 || set "PYL=py -3"

rem --- 1. MySQL phai dang chay ---
call :port_open 3306 || (
  echo [!] MySQL CHUA BAT.
  echo     Dang mo XAMPP Control Panel: bam Start o dong Apache va MySQL,
  echo     doi chu chuyen xanh, roi bam dup lai file 1_CAI_DAT.bat.
  if exist "%XAMPP%\xampp-control.exe" start "" "%XAMPP%\xampp-control.exe"
  goto :end
)

rem --- 2. Khoa bi mat dung chung PHP va Python ---
echo [1/5] Sinh khoa bi mat dung chung PHP - Python...
%PYL% scripts\setup_secrets.py || goto :fail
echo.

rem --- 3. Gan thu muc web vao XAMPP + import CSDL ---
set "SKIPDB="
"%MYSQL%" -u root -N -B -e "SHOW DATABASES LIKE 'vishing_detector'" 2>nul | findstr /C:"vishing_detector" >nul
if not errorlevel 1 (
  echo CSDL vishing_detector DA CO SAN. Import lai se XOA HET du lieu cu - cuoc goi, tai khoan.
  choice /C YN /M "Import lai CSDL tu dau"
  if errorlevel 2 set "SKIPDB=-SkipDb"
)
echo [2/5] Gan thu muc web vao XAMPP va import CSDL...
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_xampp.ps1 %SKIPDB% || goto :fail
echo.

rem --- 4. Moi truong Python + thu vien ---
echo [3/5] Tao moi truong Python tai ai_service\.venv ...
if not exist "%VENV_PY%" (
  %PYL% -m venv ai_service\.venv || goto :fail
)
echo [4/5] Cai thu vien Python - lan dau tai khoang 1-2 GB, can Internet, mat 5-15 phut...
"%VENV_PY%" -m pip install --disable-pip-version-check --upgrade pip
"%VENV_PY%" -m pip install --disable-pip-version-check -r ai_service\requirements.txt || goto :fail
echo.

rem --- 5. Mo hinh van ban baseline ---
echo [5/5] Huan luyen mo hinh van ban baseline - vai giay...
"%VENV_PY%" scripts\train_baseline.py || goto :fail

echo.
echo ============================================================
echo   CAI DAT XONG!  Tu gio moi lan dung chi can bam: 2_CHAY.bat
echo   Tai khoan demo: admin / Admin@123  - nho doi mat khau
echo ============================================================
goto :end

:fail
echo.
echo [LOI] Buoc ngay phia tren bi loi. Doc thong bao loi o tren va
echo       xem muc "Loi thuong gap" trong README.md.

:end
echo.
pause
exit /b

rem --- Ham: kiem tra cong %1 co dang mo khong (0 = co) ---
:port_open
powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort %1 -State Listen -ErrorAction SilentlyContinue) { exit 0 } else { exit 1 }"
exit /b %errorlevel%
