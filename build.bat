@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
echo ==============================================
echo   Justick AI Lite - build (single small EXE)
echo ==============================================

set "PY="
call :findpy
if not defined PY (
  echo Python not found. Trying to install Python 3.12 via winget...
  winget install -e --id Python.Python.3.12 --scope user --accept-source-agreements --accept-package-agreements
  call :findpy
)
if not defined PY (
  echo [ERROR] Python not found. Install Python 3.12 from https://www.python.org/downloads/release/python-31210/
  echo Tick "Add python.exe to PATH" and "tcl/tk and IDLE". Python is needed on the BUILD machine only.
  goto :err
)
echo [1/5] Python: %PY%
%PY% -c "import tkinter" || (echo [ERROR] Python has no tkinter. Reinstall Python with "tcl/tk and IDLE" ticked. & goto :err)

if not exist ".venv\Scripts\python.exe" (
  %PY% -m venv .venv || goto :err
)
call ".venv\Scripts\activate.bat" || goto :err
echo [2/5] Installing PyInstaller and Pillow
python -m pip install --upgrade pip || goto :err
pip install -r requirements.txt || goto :err

echo [3/5] Running tests
python tests\test_core.py || goto :err

echo [4/5] Building JustickAI_Lite.exe
set "EXTRA="
python -c "import sherpa_onnx_core" 2>nul && set "EXTRA=--collect-all sherpa_onnx_core"
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
pyinstaller --noconfirm --clean --onefile --windowed --name JustickAI_Lite --icon "assets\icon.ico" --add-data "assets;assets" --hidden-import PIL._tkinter_finder --hidden-import pystray._win32 --collect-all vosk --collect-all sherpa_onnx %EXTRA% --collect-all sounddevice --collect-all _sounddevice_data --exclude-module unittest --exclude-module pydoc_data main.py || goto :err

echo [5/5] Self-test of the built EXE
if exist "%TEMP%\justick_selftest.txt" del "%TEMP%\justick_selftest.txt"
start /wait "" "dist\JustickAI_Lite.exe" --selftest
set "ST=!errorlevel!"
if exist "%TEMP%\justick_selftest.txt" type "%TEMP%\justick_selftest.txt"
echo.
if not "!ST!"=="0" (
  echo [ERROR] Self-test failed.
  goto :err
)
for %%F in ("dist\JustickAI_Lite.exe") do echo DONE: %%~fF  -  %%~zF bytes
pause
exit /b 0

:findpy
for %%V in (3.12 3.11 3.13 3.10) do (
  if not defined PY (
    py -%%V --version >nul 2>nul
    if not errorlevel 1 set "PY=py -%%V"
  )
)
if not defined PY (
  for %%V in (312 311 313 310) do (
    if not defined PY (
      if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
    )
  )
)
if not defined PY (
  python --version >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
exit /b 0

:err
echo.
echo [BUILD ABORTED] See messages above.
pause
exit /b 1
