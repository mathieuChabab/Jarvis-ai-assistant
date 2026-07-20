@echo off
setlocal
cd /d "%~dp0"
title Jarvis Phase 3 Master

echo Jarvis folder: %cd%
echo Python file: %cd%\jarvis_phase2.py
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo ERROR: Python was not found.
    echo Install Python and enable "Add Python to PATH".
    pause
    exit /b 1
)

if not exist "jarvis_phase2.py" (
    echo ERROR: jarvis_phase2.py was not found in this folder.
    echo Put this launcher in the same folder as jarvis_phase2.py.
    pause
    exit /b 1
)

echo Checking Python syntax...
python -m py_compile "%~dp0jarvis_phase2.py"
if errorlevel 1 (
    echo.
    echo ERROR: jarvis_phase2.py contains a Python syntax error.
    echo Read the error shown above.
    pause
    exit /b 1
)

where ollama >nul 2>nul
if errorlevel 1 (
    echo WARNING: Ollama was not found in PATH.
    echo Jarvis can still start, but AI reasoning will not work until Ollama is installed.
    echo.
) else (
    ollama list >nul 2>nul
    if errorlevel 1 (
        echo Starting Ollama...
        start "" "ollama app"
        timeout /t 2 /nobreak >nul
    )
)

echo Starting Jarvis...
echo.
python "%~dp0jarvis_phase2.py"

if errorlevel 1 (
    echo.
    echo Jarvis stopped with an error. Read the message above.
    pause
)

endlocal
