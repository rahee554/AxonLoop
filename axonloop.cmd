@echo off
rem AxonLoop dev shim: runs the engine from src/ (python -m axonloop). Usage: axonloop.cmd setup ^| install DIR --apply ^| ...
rem `python` may be the Windows Store stub (it exists but does not run), so test that it really runs, then fall back to `py -3`.
setlocal
set "PYTHONPATH=%~dp0src;%PYTHONPATH%"
python -c "import sys" >nul 2>nul
if errorlevel 1 (
  py -3 -m axonloop %*
) else (
  python -m axonloop %*
)
exit /b %errorlevel%
