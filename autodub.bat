@echo off
setlocal
set "ROOT=%~dp0"
if not exist "%ROOT%.venv\Scripts\python.exe" (
  echo Chua cai dat. Chay install.bat truoc.
  exit /b 1
)
set "PYTHONPATH=%ROOT:~0,-1%"
set "PYTHONUTF8=1"
set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"
"%ROOT%.venv\Scripts\python.exe" -m autodub %*
exit /b %ERRORLEVEL%
