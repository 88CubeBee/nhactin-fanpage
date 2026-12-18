@echo off
chcp 65001 >nul
rem Chay bo test cua phan loi (khong can giao dien).
cd /d "%~dp0.."
call "%~dp0_uv.bat" || goto :err
set UV_PYTHON_PREFERENCE=only-managed
"%UV%" run --no-project --python 3.12 python scripts\check_secrets.py
"%UV%" run --no-project --python 3.12 python -m unittest discover -s tests -p "test_*.py"
:err
pause
