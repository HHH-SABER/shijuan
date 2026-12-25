@echo off
rem =======================================================================
rem  Shijuan Modern Desktop Launcher (React + FastAPI + pywebview / Edge App)
rem  IMPORTANT: Keep pure ASCII to avoid cmd UTF-8 parsing issues.
rem =======================================================================
chcp 65001 >nul 2>&1
setlocal
cd /d "%~dp0"
title Shijuan Modern Desktop

set "PYTHON_EXE="
if exist ".runtime\python314\python.exe" set "PYTHON_EXE=%~dp0.runtime\python314\python.exe"
if not defined PYTHON_EXE if exist ".venv\Scripts\python.exe" (
    set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
)
if not defined PYTHON_EXE (
    where python >nul 2>&1 && set "PYTHON_EXE=python"
)
if not defined PYTHON_EXE (
    echo [ERROR] Python not found. Please set up .runtime or .venv first.
    pause
    exit /b 1
)

set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
set "PYTHONPATH=%~dp0源码"

echo [START] Launching Shijuan Modern Desktop...
"%PYTHON_EXE%" -m desktop_shell %*

if errorlevel 1 (
    echo.
    echo [WARN] Program exited with code %ERRORLEVEL%
    pause
)
endlocal
