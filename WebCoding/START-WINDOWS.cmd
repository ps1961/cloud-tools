@echo off
setlocal
cd /d "%~dp0"
if exist .venv\Scripts\python.exe goto install
where py >nul 2>nul
if errorlevel 1 (python -m venv .venv) else (py -3 -m venv .venv)
if errorlevel 1 goto failed
:install
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo Open http://127.0.0.1:8080/ when Uvicorn is ready. Stop with Ctrl+C.
.venv\Scripts\python.exe local.py
if not errorlevel 1 exit /b 0
:failed
echo Check Python 3.12, network access and port 8080.
pause
exit /b 1
