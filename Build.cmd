@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3.13 -m venv .venv || goto failed
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt -r requirements-build.txt || goto failed
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --onefile --windowed --name CSS-Map-Manager app.py || goto failed
echo Fertig. Die EXE liegt in dist\CSS-Map-Manager.exe.
pause
exit /b 0

:failed
echo Der Windows-Build ist fehlgeschlagen.
pause
exit /b 1
