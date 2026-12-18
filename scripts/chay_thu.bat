@echo off
chcp 65001 >nul
rem Chay thu tu ma nguon (danh cho nguoi phat trien). Nhan vien dung file NhacTinFanpage.exe.
rem Chay thu KHONG BAO GIO dung du lieu that: file nay tu dat thu muc du lieu rieng + cong khoa rieng,
rem nen khong dung toi %APPDATA%\NhacTinFanpage va khong tranh cong 47811 voi app dang chay that.
set "NHACTIN_DATA_DIR=%TEMP%\nhactin-dev"
set "NHACTIN_LOCK_PORT=47911"
echo Du lieu chay thu: %NHACTIN_DATA_DIR%  (cong khoa %NHACTIN_LOCK_PORT%)
cd /d "%~dp0.."
call "%~dp0_uv.bat" || goto :err
set UV_PYTHON_PREFERENCE=only-managed
echo Dang mo app tu ma nguon (lan dau uv tu tai Python, mat khoang 1 phut)...
echo Cua so den nay tu dong khi app thoat. Neu app loi, no se dung lai de ban doc.
"%UV%" run --no-project --python 3.12 --with pystray --with pillow python src\nhactin_app.pyw
if errorlevel 1 goto :err
cd /d "%TEMP%"
exit /b 0
:err
echo.
echo Co loi o tren. Chup man hinh gui lai.
pause
exit /b 1
