@echo off
rem AxonLoop project shim: runs .axonloop\axonloop.py (the engine version this project pins).
rem `python` may be the Windows Store stub (it exists but does not run), so test that it really runs, then fall back to `py -3`.
setlocal
cd /d "%~dp0"
python -c "import sys" >nul 2>nul
if errorlevel 1 (
  py -3 "%~dp0.axonloop\axonloop.py" %*
) else (
  python "%~dp0.axonloop\axonloop.py" %*
)
exit /b %errorlevel%
