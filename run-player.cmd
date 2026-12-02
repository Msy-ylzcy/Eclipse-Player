@echo off
setlocal
set "ROOT=%~dp0"
for %%I in (pythonw.exe) do set "PYTHONW=%%~$PATH:I"
if not defined PYTHONW if exist "%LOCALAPPDATA%\Programs\Python\Python313\pythonw.exe" set "PYTHONW=%LOCALAPPDATA%\Programs\Python\Python313\pythonw.exe"
if not defined PYTHONW (
  echo pythonw.exe was not found. Install Python 3.13 or run run-player-debug.cmd.
  exit /b 1
)
start "" "%PYTHONW%" "%ROOT%main.py" %*
