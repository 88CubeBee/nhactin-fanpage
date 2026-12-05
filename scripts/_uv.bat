@echo off
rem Tim uv; chua co thi tu cai (khong can quyen admin). Ket qua: bien UV.
where uv >nul 2>nul && (set "UV=uv" & exit /b 0)
if exist "%USERPROFILE%\.local\bin\uv.exe" (set "UV=%USERPROFILE%\.local\bin\uv.exe" & exit /b 0)
echo Chua co uv - dang tu tai ve (khong can quyen admin)...
powershell -NoProfile -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
if exist "%USERPROFILE%\.local\bin\uv.exe" (set "UV=%USERPROFILE%\.local\bin\uv.exe" & exit /b 0)
echo LOI: khong tai duoc uv.
exit /b 1
