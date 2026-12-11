@echo off
REM myAISky backend server launcher (run from anywhere; always starts in this folder)
cd /d "%~dp0"
echo ============================================================
echo  myAISky server starting...
echo  Open in browser: http://127.0.0.1:8000
echo  Stop: press Ctrl+C in this window
echo ============================================================
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
pause
