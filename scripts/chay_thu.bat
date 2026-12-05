@echo off
chcp 65001 >nul
rem Chay thu tu ma nguon (danh cho nguoi phat trien). Nhan vien dung file NhacTinFanpage.exe.
cd /d "%~dp0.."
call "%~dp0_uv.bat" || goto :err
set UV_PYTHON_PREFERENCE=only-managed
echo Dang mo app tu ma nguon (lan dau uv tu tai Python, mat khoang 1 phut)...
echo Cua so den nay tu dong khi app thoat. Neu app loi, no se dung lai de ban doc.
"%UV%" run --no-project --python 3.12 --with pystray --with pillow python src\fanpage_alert.pyw
if errorlevel 1 goto :err
cd /d "%TEMP%"
exit /b 0
:err
echo.
echo Co loi o tren. Chup man hinh gui lai.
pause
exit /b 1
