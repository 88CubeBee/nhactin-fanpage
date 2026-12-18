@echo off
chcp 65001 >nul
rem Build tren may minh (khong bat buoc: GitHub tu build khi day tag vX.Y.Z).
rem Ket qua: release\NhacTinFanpage\  gom DUNG 2 file: NhacTinFanpage.exe + HUONG_DAN.html
cd /d "%~dp0.."
echo === Dong goi Nhac tin Fanpage ===
call "%~dp0_uv.bat" || goto :err
set UV_PYTHON_PREFERENCE=only-managed
"%UV%" run --no-project --python 3.12 python scripts\check_secrets.py || goto :err
"%UV%" run --no-project --python 3.12 --with-requirements requirements-build.txt pyinstaller --noconfirm --onefile --noconsole --name NhacTinFanpage --paths src --hidden-import pystray._win32 --add-data "src\web;web" --add-data "src\topic_words_fnb.txt;." src\nhactin_app.pyw || goto :err
if exist release\NhacTinFanpage rmdir /s /q release\NhacTinFanpage
mkdir release\NhacTinFanpage
copy /Y dist\NhacTinFanpage.exe release\NhacTinFanpage\ >nul || goto :err
"%UV%" run --no-project --python 3.12 python scripts\export_help.py release\NhacTinFanpage\HUONG_DAN.html || goto :err
echo.
echo XONG. Thu muc giao cho nhan vien: %CD%\release\NhacTinFanpage
explorer "%CD%\release\NhacTinFanpage"
pause
cd /d "%TEMP%"
exit /b 0
:err
echo.
echo LOI. Chup man hinh nay gui lai.
pause
exit /b 1
