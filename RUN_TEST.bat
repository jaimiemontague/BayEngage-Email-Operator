@echo off
title BayEngage API Test
echo.
echo =====================================================
echo  BayEngage API Connection Test
echo =====================================================
echo.

:: Check if Python is available
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python not found.
    echo Please install Python from https://python.org
    echo Make sure to check "Add Python to PATH" during install.
    pause
    exit /b 1
)

:: Install requests if needed
echo Installing required Python packages...
pip install requests -q

echo.
echo Running test...
echo.

:: Run from the script's own directory so relative paths work
cd /d "%~dp0"
python bayengage_test.py

:: If python exited with error, pause is already inside the script
:: but add a fallback here
if errorlevel 1 pause
