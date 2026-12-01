@echo off
setlocal DisableDelayedExpansion
set "SETUP=%~dp0Cai-Dat-Windows.ps1"
set "POWERSHELL=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"

if "%~1"=="" goto launch
if /i "%~1"=="--check" goto check
if /i "%~1"=="--update-youtube" goto update
echo Usage: %~nx0 [--check ^| --update-youtube]
exit /b 2

:check
"%POWERSHELL%" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%SETUP%" -CheckOnly
exit /b %errorlevel%

:update
"%POWERSHELL%" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%SETUP%" -UpdateYouTube
exit /b %errorlevel%

:launch
"%POWERSHELL%" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%SETUP%"
if not errorlevel 1 exit /b 0
echo.
pause
exit /b 1
