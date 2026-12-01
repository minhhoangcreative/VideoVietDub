@echo off
setlocal DisableDelayedExpansion
set "choose="
if "%~1"=="" set "choose=-ChooseInstaller"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0Dong-Goi-Zip.ps1" %choose% %*
set "result=%errorlevel%"
if "%~1"=="" (
    echo.
    pause
)
exit /b %result%
