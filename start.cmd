@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" py -3.12 -m venv .venv
if errorlevel 1 goto error
.venv\Scripts\python.exe setup_assets.py || goto error
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto error
echo Open http://127.0.0.1:8002 when the server is ready.
.venv\Scripts\python.exe serve.py
if not errorlevel 1 exit /b 0
:error
echo Startup failed. Check Python 3.12 and the installation log above.
pause
exit /b 1
