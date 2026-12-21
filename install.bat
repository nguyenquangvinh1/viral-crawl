@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PY="
for %%C in ("py -3.12" "py -3.13" "py -3.14" "py -3" "python") do (
  if not defined PY (
    %%~C -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) and sys.maxsize > 2**32 else 1)" >nul 2>nul && set "PY=%%~C"
  )
)
if not defined PY (
  echo Chua tim thay Python 3.11+ 64-bit.
  echo Cai Python 3.12 tu https://www.python.org/downloads/ va tick "Add python.exe to PATH", roi chay lai install.bat
  pause
  exit /b 1
)
echo Dung Python: %PY%
%PY% install.py
set "CODE=%ERRORLEVEL%"
echo.
pause
exit /b %CODE%
