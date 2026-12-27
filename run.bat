@echo off
title Tamper-Evident Ledger
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 launch.py %*
) else (
    python launch.py %*
)
if errorlevel 1 (
    echo.
    echo The app did not start. Read the message above.
    pause
)
