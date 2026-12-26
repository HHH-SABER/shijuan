@echo off
rem Remote control watchdog: auto-restart 5s after exit
chcp 65001 >nul
setlocal
set "ROOT_DIR=%~dp0.."
if not exist "%ROOT_DIR%\启动远控.bat" if defined SHIJUAN_ROOT set "ROOT_DIR=%SHIJUAN_ROOT%"
if not exist "%ROOT_DIR%\启动远控.bat" (
    echo [ERROR] Shijuan project root not found. Re-run 安装远控服务.bat from project 脚本\ folder.
    pause
    exit /b 1
)
cd /d "%ROOT_DIR%"
set SHIJUAN_NO_PAUSE=1
:loop
call "%ROOT_DIR%\启动远控.bat"
echo [WATCHDOG] Remote server exited, restarting in 5s (Ctrl+C to stop)...
timeout /t 5 /nobreak >nul
goto loop
