@echo off
rem Register / unregister Shijuan remote control auto-start in user Startup folder
chcp 65001 >nul
setlocal
set "STARTUP_DIR=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "TARGET_BAT=%STARTUP_DIR%\shijuan-remote-watchdog.bat"
set "LEGACY_BAT=%STARTUP_DIR%\远控服务.bat"
if /i "%~1"=="uninstall" goto UNINSTALL
if /i "%~1"=="卸载" goto UNINSTALL

for %%I in ("%~dp0..") do set "PROJ_ROOT=%%~fI"
(
    echo @echo off
    echo chcp 65001 ^>nul
    echo set "SHIJUAN_ROOT=%PROJ_ROOT%"
    echo call "%PROJ_ROOT%\脚本\远控守护.bat"
) > "%TARGET_BAT%"
if errorlevel 1 (
    echo [ERROR] Failed to write startup launcher: %TARGET_BAT%
) else (
    echo [OK] Registered auto-start watchdog at: %TARGET_BAT%
    echo      Project root: %PROJ_ROOT%
    echo      To remove: %~nx0 uninstall
)
pause
exit /b 0

:UNINSTALL
del /q "%TARGET_BAT%" 2>nul
del /q "%LEGACY_BAT%" 2>nul
echo [OK] Unregistered auto-start watchdog.
pause
exit /b 0
