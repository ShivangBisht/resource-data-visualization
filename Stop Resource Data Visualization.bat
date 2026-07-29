@echo off
for /f "tokens=5" %%a in ('netstat -aon ^| findstr ":8501" ^| findstr "LISTENING"') do taskkill /PID %%a /F >nul 2>&1
echo Resource Data Visualization stopped.
timeout /t 2 >nul
