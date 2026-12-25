@echo off
rem =======================================================================
rem  Shijuan Modern Desktop Launcher (React + FastAPI + pywebview / Edge)
rem  IMPORTANT: Pure ASCII + CRLF only (cmd.exe corrupts LF/UTF-8 offsets).
rem  Double-click launches via pythonw.exe (no lingering black cmd window).
rem  Pass --console or --help to run attached to the console.
rem =======================================================================
setlocal
cd /d "%~dp0"
title Shijuan Modern Desktop

set "PYTHON_EXE="
set "PYTHONW_EXE="
if exist ".runtime\python314\python.exe" set "PYTHON_EXE=%~dp0.runtime\python314\python.exe"
if exist ".runtime\python314\pythonw.exe" set "PYTHONW_EXE=%~dp0.runtime\python314\pythonw.exe"
if not defined PYTHON_EXE if exist ".venv\Scripts\python.exe" set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
if not defined PYTHONW_EXE if exist ".venv\Scripts\pythonw.exe" set "PYTHONW_EXE=%~dp0.venv\Scripts\pythonw.exe"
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
set "ENTRY_CODE=import pathlib, runpy, sys; p = next(pathlib.Path('.').glob('*/desktop_shell.py')); sys.path.insert(0, str(p.parent.resolve())); sys.argv = [str(p)] + sys.argv[1:]; runpy.run_path(str(p), run_name='__main__')"

if "%~1"=="" if defined PYTHONW_EXE (
    start "" "%PYTHONW_EXE%" -c "%ENTRY_CODE%"
    endlocal
    exit /b 0
)

if /I "%~1"=="--console" shift
echo [START] Launching Shijuan Modern Desktop (console mode)...
"%PYTHON_EXE%" -c "%ENTRY_CODE%" %*

if errorlevel 1 (
    echo.
    echo [WARN] Program exited with code %ERRORLEVEL%
    pause
)
endlocal
