@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3.13 -m venv .venv || goto failed
)
".venv\Scripts\python.exe" -c "import PIL,py7zr,rarfile" >nul 2>&1
if errorlevel 1 (
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
)
".venv\Scripts\python.exe" app.py || goto failed
exit /b 0

:failed
echo Start fehlgeschlagen. Pruefe Python 3.13 und die Hinweise in README.md.
pause
exit /b 1
