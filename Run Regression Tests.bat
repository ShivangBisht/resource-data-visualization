@echo off
setlocal
cd /d "%~dp0"

set "PYTHON_EXE=D:\WinPython\WPy64-3.13.12.0\python\python.exe"

if not exist "%PYTHON_EXE%" (
    echo.
    echo ERROR: Portable Python was not found:
    echo %PYTHON_EXE%
    echo.
    pause
    exit /b 1
)

echo Running Resource Data Visualization regression tests...
echo.

"%PYTHON_EXE%" -m unittest discover -s tests -v
set "TEST_EXIT_CODE=%ERRORLEVEL%"

echo.
if not "%TEST_EXIT_CODE%"=="0" (
    echo Regression tests FAILED.
    pause
    exit /b %TEST_EXIT_CODE%
)

echo All regression tests PASSED.
pause
exit /b 0
