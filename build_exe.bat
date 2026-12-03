@echo off
cd /d "%~dp0"
set PY=%LocalAppData%\Programs\Python\Python312\python.exe
if not exist "%PY%" set PY=python

"%PY%" -m pip install -r requirements.txt pillow -q
"%PY%" -m pip uninstall typing -y >nul 2>nul
"%PY%" -m PyInstaller --noconfirm --clean ^
  --name "DiskWatch" ^
  --windowed ^
  --onedir ^
  --noconsole ^
  --icon "assets\diskwatch.ico" ^
  --add-data "assets\diskwatch.ico;assets" ^
  --add-data "assets\diskwatch-icon.png;assets" ^
  --collect-all customtkinter ^
  gui_main.py

echo.
echo Build done: dist\DiskWatch\DiskWatch.exe
pause
