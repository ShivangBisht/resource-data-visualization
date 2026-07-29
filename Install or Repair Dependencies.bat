@echo off
setlocal
cd /d "%~dp0"
set "PYTHON_EXE=D:\WinPython\WPy64-3.13.12.0\python\python.exe"
if not exist "%PYTHON_EXE%" (echo Portable Python not found: %PYTHON_EXE% & pause & exit /b 1)
"%PYTHON_EXE%" -m pip install -r requirements.txt
if errorlevel 1 (echo Installation failed. & pause & exit /b 1)
echo Dependencies installed into portable Python.
pause
