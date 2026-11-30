@echo off
title Vision - 3D Tree Point Cloud ^& Photo Analyzer
color 0B

cd /d "%~dp0"

echo ================================================================
echo               Vision - 3D Analyzer Launcher
echo ================================================================
echo.

:: 1. Check Python
where python >nul 2>nul
if %errorlevel% equ 0 goto python_found

where py >nul 2>nul
if %errorlevel% equ 0 goto py_found

color 0C
echo [ERROR] Python not found in system PATH!
echo Please install Python 3.9 - 3.12 from python.org
echo IMPORTANT: Make sure to check "Add python.exe to PATH" during installation.
echo.
pause
exit /b 1

:py_found
set "PYTHON_CMD=py"
goto check_venv

:python_found
set "PYTHON_CMD=python"

:check_venv
echo [OK] Python found: %PYTHON_CMD%

set "VENV_DIR=.venv"

:: 2. Validate existing venv
if not exist "%VENV_DIR%" goto create_venv
if not exist "%VENV_DIR%\Scripts\python.exe" goto recreate_venv

"%VENV_DIR%\Scripts\python.exe" -c "pass" >nul 2>nul
if %errorlevel% equ 0 goto activate_venv

:recreate_venv
echo [WARNING] Existing .venv is broken or points to a missing Python.
echo Recreating .venv...
rmdir /s /q "%VENV_DIR%"

:create_venv
echo [STEP 1/3] Creating virtual environment (.venv)...
%PYTHON_CMD% -m venv "%VENV_DIR%"
if %errorlevel% neq 0 (
    color 0C
    echo [ERROR] Failed to create virtual environment!
    pause
    exit /b 1
)
echo [OK] Virtual environment created (.venv).

:activate_venv
call "%VENV_DIR%\Scripts\activate.bat"
if %errorlevel% neq 0 (
    color 0C
    echo [ERROR] Failed to activate virtual environment!
    pause
    exit /b 1
)

:: 3. Check dependencies
"%VENV_DIR%\Scripts\python.exe" -c "import PyQt6, pyvista, pyvistaqt, laspy, pandas, openpyxl" >nul 2>nul
if %errorlevel% equ 0 goto launch_app

echo.
echo [STEP 2/3] Installing dependencies from requirements.txt...
echo Please wait, this is only needed on the first run...
echo.
python -m pip install --upgrade pip
pip install -r requirements.txt
if %errorlevel% neq 0 (
    color 0C
    echo.
    echo [ERROR] Failed to install dependencies!
    echo Please check your internet connection.
    pause
    exit /b 1
)
echo [OK] All dependencies installed successfully!

:launch_app
echo.
echo [STEP 3/3] Launching Vision...
echo ================================================================
python vision_app.py %*

if %errorlevel% neq 0 (
    color 0C
    echo.
    echo [ERROR] Application exited with error code: %errorlevel%
    pause
)
