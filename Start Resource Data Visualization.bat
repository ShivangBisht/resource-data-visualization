@echo off
setlocal
cd /d "%~dp0"
title Resource Data Visualization Launcher

set "PYTHON_EXE=D:\WinPython\WPy64-3.13.12.0\python\python.exe"
set "APP_URL=http://localhost:8501"

if not exist "%PYTHON_EXE%" (
    echo Portable Python was not found at:
    echo %PYTHON_EXE%
    echo Update PYTHON_EXE in this file if WinPython is moved.
    pause
    exit /b 1
)

"%PYTHON_EXE%" -c "import streamlit, pandas, openpyxl, plotly" >nul 2>&1
if errorlevel 1 (
    echo Required components are missing from portable Python.
    echo Run: Install or Repair Dependencies.bat
    pause
    exit /b 1
)

rem If the app is already running, simply open it.
netstat -aon | findstr ":8501" | findstr "LISTENING" >nul 2>&1
if not errorlevel 1 (
    start "" "%APP_URL%"
    exit /b 0
)

rem Start the app in a minimized server window, then open the browser.
start "Resource Data Visualization Server" /min "%PYTHON_EXE%" -m streamlit run app.py --server.port 8501 --server.headless true --browser.gatherUsageStats false
timeout /t 3 /nobreak >nul
start "" "%APP_URL%"
exit /b 0
