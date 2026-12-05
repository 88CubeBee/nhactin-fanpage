@echo off
chcp 65001 >nul
rem Cai git pre-commit hook: moi lan commit tu do token, thay token thi CHAN commit.
cd /d "%~dp0.."
if not exist ".git" (
  echo Chua co .git - hay chay "git init" truoc.
  pause
  exit /b 1
)
copy /Y "scripts\pre-commit" ".git\hooks\pre-commit" >nul || goto :err
echo Da cai pre-commit hook: commit co token se bi chan.
pause
exit /b 0
:err
echo LOI: khong chep duoc hook.
pause
exit /b 1
