@echo off
setlocal
cd /d "%~dp0"
"runtime\python.exe" -B -u launch.py %*
if errorlevel 1 (
    echo StudyFlow could not start. See the message above.
    pause
    exit /b 1
)
