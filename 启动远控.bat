@echo off
rem Shijuan Remote Control Server Launcher (ASCII-only + UTF-8 safe)
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHON_EXE=%~dp0.runtime\python314\python.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" (
    echo [ERROR] Python runtime not found. Set up .runtime or .venv first.
    pause
    exit /b 1
)

"%PYTHON_EXE%" -c "import fastapi, uvicorn" >nul 2>&1
if errorlevel 1 (
    echo [WARN] fastapi/uvicorn missing. Installing from requirements.txt...
    "%PYTHON_EXE%" -m pip install -r requirements.txt
)

set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set "PYTHONPATH=%~dp0源码"

"%PYTHON_EXE%" -m 远控
if not "%SHIJUAN_NO_PAUSE%"=="1" if not "%远控_无暂停%"=="1" pause
