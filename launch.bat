@echo off
cd /d "%~dp0"
title UPI Fraud Pattern Analyzer Launcher
color 0B

:: ------------------------------------
::      DEVELOPER INTRO ANIMATION
:: ------------------------------------
cls
echo.
echo.
echo.
echo.
echo.
echo                    Initializing...
timeout /t 1 /nobreak >nul

cls
echo.
echo.
echo.
echo.
echo.
echo            [ Loading Forensics Engine... ]
timeout /t 1 /nobreak >nul

cls
color 0A
echo.
echo.
echo  ============================================================
echo.
echo         ____  _____   _____ _____ _
echo        ^|    ^|   __^|  ^|  ^|  ^|   __^| ^|
echo        ^|  ^|  ^|   __^|  ^|  ^|  ^|   __^| ^|__
echo        ^|____/^|_____^|  \___/ ^|_____^|____^|
echo.
echo         FORENSICS ENGINE v2.0
echo  ============================================================
timeout /t 2 /nobreak >nul

cls
color 0B
echo.
echo.
echo  ==============================================================
echo.
echo        ***  UPI FRAUD PATTERN ANALYZER  ***
echo.
echo    A.E.G.I.S -- Advanced Forensics Intelligence System
echo.
echo  ==============================================================
timeout /t 1 /nobreak >nul
echo.
echo            Developed by
timeout /t 1 /nobreak >nul
echo.
color 0E
echo      ***   A B H I S H E K   A G R A W A L   ***
color 0B
timeout /t 1 /nobreak >nul
echo.
echo  ==============================================================
echo.
timeout /t 2 /nobreak >nul

cls
color 0B
echo ======================================================================
echo        ***  UPI FRAUD PATTERN ANALYZER FORENSICS LAUNCHER  ***
echo ======================================================================
echo.

:: 1. Check Python installation
echo [*] Checking Python installation...
set "GLOBAL_PYTHON=python"
python --version >nul 2>&1
if %errorlevel% equ 0 goto python_ok

py --version >nul 2>&1
if %errorlevel% equ 0 (
    set "GLOBAL_PYTHON=py"
    goto python_ok
)

color 0C
echo [X] Error: Python was not found in your system PATH.
echo     Please install Python 3.8+ and ensure "Add Python to PATH" is checked.
echo.
pause
exit /b 1

:python_ok
echo [OK] Python is available.
echo.

:: 1b. Identify and set virtual environment python path
set "PY_EXE=%GLOBAL_PYTHON%"
if not exist "%~dp0.venv\Scripts\python.exe" goto check_venv
if not exist "%~dp0.venv\Scripts\activate.bat" goto check_venv
echo [*] Virtual environment (.venv) detected.
call "%~dp0.venv\Scripts\activate.bat"
set "PY_EXE=%~dp0.venv\Scripts\python.exe"
echo [OK] Virtual environment activated.
echo.
goto check_venv_done

:check_venv
if not exist "%~dp0venv\Scripts\python.exe" goto check_venv_done
if not exist "%~dp0venv\Scripts\activate.bat" goto check_venv_done
echo [*] Virtual environment (venv) detected.
call "%~dp0venv\Scripts\activate.bat"
set "PY_EXE=%~dp0venv\Scripts\python.exe"
echo [OK] Virtual environment activated.
echo.

:check_venv_done

:: 2. Install/verify backend requirements
echo [*] Verifying backend dependencies...
"%PY_EXE%" -c "import fastapi, uvicorn, pandas, numpy, sklearn, networkx, pydantic, sqlalchemy, pdfplumber, pypdf, multipart, openpyxl, joblib" >nul 2>nul
if %errorlevel% equ 0 goto dependencies_ok

echo [!] Some dependencies are missing or require updates.
echo [*] Installing dependencies from requirements.txt (this may take a moment)...
cd backend
"%PY_EXE%" -m pip install -r requirements.txt
if %errorlevel% equ 0 goto install_ok

color 0E
echo [!] Warning: Some package installations failed or were skipped.
echo     Attempting to run the server anyway...
goto start_server

:install_ok
echo [OK] All dependencies installed successfully.
goto start_server

:dependencies_ok
echo [OK] All dependencies are already installed. Skipping slow download check!
cd backend

:start_server
echo.

:: 3. Start Backend server in a separate window (keeps open on crash using cmd /k)
echo [*] Starting FastAPI Backend server on http://127.0.0.1:8000 ...
start "UPI Fraud Pattern Analyzer Backend" cmd /k ""%PY_EXE%" -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload"
echo.

:: 4. Wait for server startup
echo [*] Waiting 3 seconds for uvicorn server to initialize...
ping 127.0.0.1 -n 4 >nul
echo.

:: 5. Open Web App in browser
echo [*] Launching your default browser...
start http://127.0.0.1:8000/index.html
echo.
echo ======================================================================
echo [OK] SUCCESS: UPI Fraud Pattern Analyzer is running!
echo     - Backend and Static UI: http://127.0.0.1:8000
echo     - Close this window or the backend console window to stop.
echo ======================================================================
echo.
pause
