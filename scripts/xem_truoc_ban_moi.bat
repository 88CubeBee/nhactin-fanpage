@echo off
chcp 65001 >nul
rem Xem truoc luong "co ban moi" (cham do, khung thay doi, nut Kiem tra / Tai va cai) KHONG can phat hanh that.
rem Danh cho nguoi phat trien. Khong dung du lieu that: du lieu rieng + cong khoa rieng, exe chep sang thu muc tam.
rem   xem_truoc_ban_moi.bat         -> mo exe trong release\ (ban 2.2.0) + may chu GitHub gia bao co ban 2.3.0
rem   xem_truoc_ban_moi.bat build   -> build them 1 exe gia so ban 2.3.0 (khong sua src\) de nut Tai va cai len ban that
setlocal
cd /d "%~dp0.."
set "PREV=%TEMP%\nhactin-preview"
set "NEW_VER=2.3.0"
set "PORT=47950"
call "%~dp0_uv.bat" || goto :err
set UV_PYTHON_PREFERENCE=only-managed

if not exist "release\NhacTinFanpage\NhacTinFanpage.exe" (
  echo Chua co release\NhacTinFanpage\NhacTinFanpage.exe. Chay scripts\build_exe.bat truoc.
  goto :err
)

if /i "%~1"=="build" (
  echo === Build exe gia so ban %NEW_VER% tu ban sao src ===
  "%UV%" run --no-project --python 3.12 python scripts\gia_lap_ban_moi.py --prepare-src "%PREV%\src-ban-moi" --new %NEW_VER% || goto :err
  "%UV%" run --no-project --python 3.12 --with-requirements requirements-build.txt pyinstaller --noconfirm --onefile --noconsole --name NhacTinFanpage --paths "%PREV%\src-ban-moi" --hidden-import pystray._win32 --add-data "%PREV%\src-ban-moi\web;web" --add-data "%PREV%\src-ban-moi\topic_words_fnb.txt;." --distpath "%PREV%\ban-moi" --workpath "%PREV%\build" --specpath "%PREV%\build" "%PREV%\src-ban-moi\nhactin_app.pyw" || goto :err
  copy /Y release\NhacTinFanpage\HUONG_DAN.html "%PREV%\ban-moi\" >nul
)

rem Moi lan chay: chep lai exe "ban cu" de thu nut Tai va cai bao nhieu lan cung duoc.
if exist "%PREV%\app" rmdir /s /q "%PREV%\app"
mkdir "%PREV%\app"
copy /Y release\NhacTinFanpage\* "%PREV%\app\" >nul || goto :err

set "NEW_EXE=%PREV%\ban-moi\NhacTinFanpage.exe"
if not exist "%NEW_EXE%" (
  set "NEW_EXE=%CD%\release\NhacTinFanpage\NhacTinFanpage.exe"
  echo Luu y: chua build exe gia %NEW_VER%, zip se chua chinh exe hien tai. Muon cai len ban %NEW_VER% that: xem_truoc_ban_moi.bat build
)

start "GitHub gia - dong cua so nay de tat" "%UV%" run --no-project --python 3.12 python scripts\gia_lap_ban_moi.py --port %PORT% --new %NEW_VER% --new-exe "%NEW_EXE%"

set "NHACTIN_DATA_DIR=%PREV%\data"
set "NHACTIN_LOCK_PORT=47911"
set "NHACTIN_UPDATE_API=http://127.0.0.1:%PORT%"
echo Du lieu xem truoc: %NHACTIN_DATA_DIR%  (cong khoa %NHACTIN_LOCK_PORT%)
echo Dang mo app... Vao Cai dat - Ban moi, bam "Kiem tra ban moi".
ping -n 4 127.0.0.1 >nul
start "" "%PREV%\app\NhacTinFanpage.exe"
endlocal
exit /b 0
:err
echo.
echo Co loi o tren.
pause
exit /b 1
